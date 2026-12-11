import logging
from datetime import timedelta
from decimal import Decimal
import resend
from django.contrib.auth.hashers import check_password, make_password
from django.core.paginator import Paginator
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.db import IntegrityError, transaction
from django.db.models import Avg, BooleanField, Count, Exists, OuterRef, Q, Value
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods, require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.conf import settings
from google.oauth2 import id_token
from google.auth.transport import requests
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Place, Category, Review, UserProfile, PlaceImage, MenuItem
from .constants import NADIA_LOCATION_FILTERS
from .forms import MenuItemForm, UserRegistrationForm, PlaceForm
from .services.otp_service import generate_otp
from .services.otp_rate_limit import otp_send_rate_limited

logger = logging.getLogger(__name__)
OTP_MAX_ATTEMPTS = 5
PLACES_PER_PAGE = 12

@api_view(['GET'])
def api_search_places(request):
    query = request.GET.get('q', '').strip()
    location = request.GET.get('location', '').strip()

    places = Place.objects.filter(is_approved=True).select_related('category')

    if query:
        places = places.filter(
            Q(name__icontains=query) |
            Q(description__icontains=query) |
            Q(address__icontains=query)
        )
    if location:
        places = places.filter(location__iexact=location)

    data = [
        {
            'id': p.id,
            'name': p.name,
            'address': p.address,
            'rating': getattr(p, 'rating', None),
            'image': p.image.url if p.image else None,
            'category': p.category.name if p.category else "General"
        } for p in places[:8]
    ]
    return Response(data)


def signup_view(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            email = form.cleaned_data.get('email')
            password = form.cleaned_data.get('password')
            role = form.cleaned_data.get('role', 'customer')

            # ১. ডাটাবেজে ইউজারনেম বা ইমেইল ইতিমধ্যে আছে কিনা পরীক্ষা
            if User.objects.filter(username=username).exists():
                messages.error(request, "Username is already taken.")
                return render(request, 'places/signup.html', {'form': form})

            if User.objects.filter(email=email).exists():
                messages.error(request, "Email is already registered.")
                return render(request, 'places/signup.html', {'form': form})

            if otp_send_rate_limited(request, email):
                messages.error(
                    request,
                    "Too many OTP requests. Please wait before trying again.",
                )
                return render(request, 'places/signup.html', {'form': form})

            otp = generate_otp()
            request.session['signup_data'] = {
                'username': username,
                'email': email,
                'password_hash': make_password(password),
                'role': role,
                'otp_hash': make_password(otp),
                'otp_expires_at': (timezone.now() + timedelta(minutes=10)).isoformat(),
                'otp_attempts': 0,
            }

            resend_api_key = getattr(settings, 'RESEND_API_KEY', '').strip()
            if settings.DEBUG and not resend_api_key.startswith('re_'):
                messages.warning(request, f"Development mode: your OTP is {otp}")
                return redirect('verify_otp')

            # ৩. Resend SDK ব্যবহার করে OTP ইমেইল পাঠানো
            try:
                resend.api_key = resend_api_key
                from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'onboarding@resend.dev')

                resend.Emails.send({
                    "from": from_email,
                    "to": [email],
                    "subject": "Verify Your Email - OTP",
                    "html": f"<p>Hello <strong>{username}</strong>,</p>"
                            f"<p>Your OTP for registration is: <strong>{otp}</strong></p>"
                            f"<p>Do not share this code with anyone.</p>",
                })
                
                messages.success(request, f"An OTP code has been sent to {email}")
                return redirect('verify_otp')
            except Exception as e:
                logger.exception("OTP email delivery failed")
                if settings.DEBUG:
                    messages.warning(request, f"Development mode: email could not be sent, so your OTP is {otp}")
                    return redirect('verify_otp')
                request.session.pop('signup_data', None)
                messages.error(request, "Signup failed because the OTP email could not be sent. Check your RESEND_API_KEY and try again.")
                return render(request, 'places/signup.html', {'form': form})
        else:
            messages.error(request, "Please correct the errors in the form.")
    else:
        form = UserRegistrationForm()

    return render(request, 'places/signup.html', {'form': form})


def verify_otp_view(request):
    signup_data = request.session.get('signup_data')

    if not signup_data:
        messages.error(request, "Session expired. Please sign up again.")
        return redirect('signup')

    if request.method == 'POST':
        user_otp = ''.join(request.POST.get('otp', '').strip().split())
        expires_at = signup_data.get('otp_expires_at')
        try:
            expiration = timezone.datetime.fromisoformat(expires_at)
            otp_expired = (
                timezone.is_naive(expiration)
                or timezone.now() >= expiration
            )
        except (TypeError, ValueError):
            otp_expired = True

        if otp_expired:
            request.session.pop('signup_data', None)
            messages.error(request, "This OTP has expired. Please sign up again to receive a new code.")
        else:
            attempts = signup_data.get('otp_attempts', 0)
            if not isinstance(attempts, int) or attempts < 0:
                attempts = OTP_MAX_ATTEMPTS

            if attempts >= OTP_MAX_ATTEMPTS:
                request.session.pop('signup_data', None)
                messages.error(request, "Too many incorrect codes. Please sign up again.")
                return redirect('signup')

            signup_data['otp_attempts'] = attempts + 1
            request.session['signup_data'] = signup_data

            if check_password(user_otp, signup_data.get('otp_hash', '')):
                try:
                    with transaction.atomic():
                        user = User(
                            username=signup_data['username'],
                            email=signup_data['email'],
                            password=signup_data['password_hash'],
                        )
                        user.save()
                        UserProfile.objects.get_or_create(
                            user=user,
                            defaults={'role': signup_data.get('role', 'customer')},
                        )
                except IntegrityError:
                    request.session.pop('signup_data', None)
                    messages.error(request, "That username or email is already registered. Please sign up again.")
                    return redirect('signup')

                request.session.pop('signup_data', None)
                login(
                    request,
                    user,
                    backend='django.contrib.auth.backends.ModelBackend',
                )
                messages.success(request, "Account verified & created successfully!")
                return redirect('home')

            if signup_data['otp_attempts'] >= OTP_MAX_ATTEMPTS:
                request.session.pop('signup_data', None)
                messages.error(request, "Too many incorrect codes. Please sign up again.")
                return redirect('signup')
            messages.error(request, "Invalid OTP! Please enter the correct code.")

    return render(request, 'places/verify_otp.html', {'email': signup_data.get('email')})


def login_view(request):
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(
                request,
                user,
                backend='django.contrib.auth.backends.ModelBackend',
            )
            
            # 🔒 নিরাপদ রিডাইরেক্ট ভ্যালিডেশন
            next_url = request.POST.get('next') or request.GET.get('next')
            if next_url and url_has_allowed_host_and_scheme(
                url=next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure()
            ):
                return redirect(next_url)
            
            return redirect('home')
        else:
            messages.error(request, "Invalid username or password.")
    else:
        form = AuthenticationForm()

    return render(request, 'places/login.html', {'form': form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect('home')


@login_required
def add_place(request):
    if request.method == 'POST':
        form = PlaceForm(request.POST, request.FILES) 
        if form.is_valid():
            place = form.save(commit=False)
            place.owner = request.user 
            place.is_approved = False
            with transaction.atomic():
                place.save()
                for image in form.cleaned_data['gallery_images']:
                    PlaceImage.objects.create(place=place, image=image)
            return redirect('store_pending')
    else:
        form = PlaceForm()

    return render(request, 'places/add_place.html', {'form': form})


@login_required
def store_pending(request):
    return render(request, 'places/store_pending.html')


@login_required
def profile_view(request):
    user_stores = Place.objects.filter(owner=request.user).select_related('category').order_by('-created_at')
    user_profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(request, 'places/profile.html', {
        'user_stores': user_stores,
        'user_profile': user_profile,
    })


@require_POST
def google_login_callback(request):
    token = request.POST.get("credential")
    if not token:
        return redirect("home")
    if not settings.GOOGLE_CLIENT_ID:
        messages.error(request, "Google sign-in is not configured.")
        return redirect("login")

    try:
        idinfo = id_token.verify_oauth2_token(
            token,
            requests.Request(),
            settings.GOOGLE_CLIENT_ID
        )

        email = idinfo.get("email")
        if (
            not isinstance(email, str)
            or not email.strip()
            or idinfo.get("email_verified") is not True
        ):
            raise ValueError("Google account email is not verified")

        email = email.strip()
        username = email.split("@")[0]

        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "username": username,
                "first_name": idinfo.get("given_name", ""),
                "last_name": idinfo.get("family_name", ""),
            }
        )

        if created:
            UserProfile.objects.get_or_create(user=user, defaults={'role': 'customer'})

        login(
            request,
            user,
            backend='django.contrib.auth.backends.ModelBackend',
        )

    except ValueError:
        messages.error(request, "Google login failed.")
        return redirect("home")

    # 🔒 নিরাপদ রিডাইরেক্ট ভ্যালিডেশন
    next_url = request.POST.get('next') or request.GET.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure()
    ):
        return redirect(next_url)

    return redirect("home")


def home(request):
    places = Place.objects.filter(is_approved=True).select_related('category').order_by("-created_at")
    
    query = request.GET.get('q')
    if query:
        places = places.filter(
            Q(name__icontains=query) |
            Q(description__icontains=query) |
            Q(address__icontains=query) |
            Q(category__name__icontains=query)
        )

    cat_id = request.GET.get('category')
    if cat_id:
        places = places.filter(category_id=cat_id)

    location_name = request.GET.get('location')
    if location_name:
        places = places.filter(location__iexact=location_name.strip())

    places = _annotate_home_place_state(places, request.user)
    places = Paginator(places, PLACES_PER_PAGE).get_page(request.GET.get('page'))
    featured = Place.objects.filter(
        is_featured=True,
        is_approved=True,
    ).select_related('category').order_by("-created_at")
    featured = _annotate_home_place_state(featured, request.user)[:6]

    pagination_query = request.GET.copy()
    pagination_query.pop('page', None)
    context = {
        "places": places,
        "pagination_query": pagination_query.urlencode(),
        "featured": featured,
        "categories": Category.objects.all(),
        "stations": NADIA_LOCATION_FILTERS,
        "selected_location": location_name,
    }
    return render(request, "places/home.html", context)


def _annotate_home_place_state(places, user):
    places = places.annotate(review_count=Count('reviews'))
    if user.is_authenticated:
        return places.annotate(
            is_in_wishlist=Exists(user.saved_places.filter(pk=OuterRef('pk')))
        )
    return places.annotate(
        is_in_wishlist=Value(False, output_field=BooleanField())
    )


def place_list(request):
    places = Place.objects.filter(is_approved=True).select_related('category', 'owner').order_by("-created_at")
    categories = Category.objects.all()

    query = request.GET.get("q")
    if query:
        places = places.filter(
            Q(name__icontains=query) |
            Q(description__icontains=query) |
            Q(address__icontains=query)
        )

    current_category = None
    cat_id = request.GET.get("category")

    if cat_id:
        places = places.filter(category_id=cat_id)
        current_category = get_object_or_404(Category, id=cat_id)

    location_name = request.GET.get("location")
    if location_name:
        places = places.filter(location__iexact=location_name.strip())

    places = Paginator(places, PLACES_PER_PAGE).get_page(request.GET.get('page'))
    pagination_query = request.GET.copy()
    pagination_query.pop('page', None)

    return render(request, "places/place_list.html", {
        "places": places,
        "pagination_query": pagination_query.urlencode(),
        "categories": categories,
        "current_category": current_category,
        "selected_location": location_name,
        "stations": NADIA_LOCATION_FILTERS,
    })


def place_detail(request, pk):
    places = Place.objects.select_related('category', 'owner')
    if not request.user.is_authenticated:
        places = places.filter(is_approved=True)
    elif not request.user.is_staff:
        places = places.filter(Q(is_approved=True) | Q(owner=request.user))
    place = get_object_or_404(places, pk=pk)

    is_already_rated = False
    if request.user.is_authenticated:
        is_already_rated = Review.objects.filter(place=place, user=request.user).exists()

    total_ratings_count = place.reviews.count()

    return render(request, "places/place_detail.html", {
        "place": place,
        "gallery_images": place.gallery_images.all(),
        "is_already_rated": is_already_rated,
        "total_ratings_count": total_ratings_count,
        "is_in_wishlist": (
            request.user.is_authenticated and
            place.saved_by.filter(id=request.user.id).exists()
        ),
    })


@login_required
@require_POST
def add_review(request, pk):
    place = get_object_or_404(Place, pk=pk)

    if Review.objects.filter(place=place, user=request.user).exists():
        messages.warning(request, "You have already rated this place!")
        return redirect("place_detail", pk=pk)

    try:
        rating_val = int(request.POST.get("rating", 5))
    except (ValueError, TypeError):
        rating_val = 5

    if rating_val < 1 or rating_val > 5:
        rating_val = 5

    Review.objects.create(
        place=place,
        user=request.user,
        rating=rating_val,
        comment=request.POST.get("comment", "").strip()
    )

    avg_val = place.reviews.aggregate(average=Avg('rating'))['average']
    if avg_val is not None:
        place.rating = Decimal(str(round(avg_val, 1)))
        place.save(update_fields=['rating'])

    messages.success(request, "Thank you for rating this place!")
    return redirect("place_detail", pk=pk)


@login_required
@require_POST
def toggle_save(request, pk):
    place = get_object_or_404(Place, pk=pk, is_approved=True)

    if place.saved_by.filter(id=request.user.id).exists():
        place.saved_by.remove(request.user)
    else:
        place.saved_by.add(request.user)

    next_url = request.POST.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)

    return redirect("place_detail", pk=pk)


@login_required
def wishlist(request):
    return render(request, "places/wishlist.html", {
        "saved_places": request.user.saved_places.filter(is_approved=True).select_related('category').order_by("-created_at")
    })


@login_required
def edit_place(request, pk):
    place = get_object_or_404(Place, pk=pk, owner=request.user)
    
    if request.method == 'POST':
        old_cover_name = place.image.name if place.image else ''
        old_cover_storage = place.image.storage
        form = PlaceForm(request.POST, request.FILES, instance=place)
        if form.is_valid():
            edited_place = form.save(commit=False)
            if form.cleaned_data['clear_cover'] and not request.FILES.get('image'):
                edited_place.image = None
            edited_place.save()
            new_cover_name = edited_place.image.name if edited_place.image else ''
            if old_cover_name and old_cover_name != new_cover_name:
                old_cover_storage.delete(old_cover_name)

            for img in form.cleaned_data['gallery_images']:
                PlaceImage.objects.create(place=edited_place, image=img)

            messages.success(request, "Store updated successfully! Gallery images added.")
            return redirect('edit_place', pk=place.pk)
    else:
        form = PlaceForm(instance=place)
        
    return render(request, 'places/edit_place.html', {
        'form': form, 
        'place': place,
        'menu_form': MenuItemForm(initial={'is_available': True}),
    })


@login_required
@require_http_methods(["GET", "POST"])
def delete_place(request, pk):
    place = get_object_or_404(Place, pk=pk)
    if request.user != place.owner and not request.user.is_staff:
        return redirect('place_detail', pk=place.pk)
    if request.method == 'POST':
        place.delete()
        messages.success(request, "Store deleted successfully.")
        return redirect('place_list')
    return render(request, 'places/delete_confirm.html', {'place': place})


@login_required
@require_POST
def add_menu_item(request, pk):
    place = get_object_or_404(Place, pk=pk, owner=request.user)
    form = MenuItemForm(request.POST)
    if form.is_valid():
        menu_item = form.save(commit=False)
        menu_item.place = place
        menu_item.save()
        messages.success(request, "Menu item added successfully!")
    else:
        messages.error(request, "Please correct the menu item details.")

    return redirect(f"{reverse('edit_place', kwargs={'pk': place.pk})}#menu-management")


@login_required
@require_POST
def edit_menu_item(request, item_id):
    menu_item = get_object_or_404(
        MenuItem,
        pk=item_id,
        place__owner=request.user,
    )
    form = MenuItemForm(request.POST, instance=menu_item)
    if form.is_valid():
        form.save()
        messages.success(request, "Menu item updated successfully.")
    else:
        messages.error(request, "Please correct the menu item details.")

    return redirect(
        f"{reverse('edit_place', kwargs={'pk': menu_item.place_id})}#menu-management"
    )


@login_required
@require_POST
def delete_menu_item(request, item_id):
    item = get_object_or_404(MenuItem, id=item_id, place__owner=request.user)
    place_pk = item.place.pk
    item.delete()
    messages.success(request, "Menu item deleted successfully!")
    return redirect('edit_place', pk=place_pk)


@login_required
@require_POST
def delete_gallery_image(request, image_id):
    img = get_object_or_404(PlaceImage, id=image_id, place__owner=request.user)
    place_pk = img.place.pk
    img.image.delete(save=False)
    img.delete()
    messages.success(request, "Gallery image removed!")
    return redirect('edit_place', pk=place_pk)