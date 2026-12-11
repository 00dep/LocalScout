from io import BytesIO
from pathlib import Path

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, ImageOps
from .models import MenuItem, Place

MAX_IMAGE_SIZE_BYTES = 2 * 1024 * 1024
MAX_PLACE_PHOTOS = 30


def optimize_uploaded_image(uploaded_file):
    original_size = uploaded_file.size
    uploaded_file.seek(0)

    with Image.open(uploaded_file) as source:
        image_format = source.format
        if getattr(source, 'n_frames', 1) != 1:
            uploaded_file.seek(0)
            return uploaded_file

        image = ImageOps.exif_transpose(source)
        output = BytesIO()
        optimized_name = None

        if image_format == 'PNG':
            save_options = {'format': 'PNG', 'optimize': True}
            for metadata_key in ('icc_profile', 'transparency'):
                if metadata_key in source.info:
                    save_options[metadata_key] = source.info[metadata_key]
            image.save(output, **save_options)
            optimized_name = Path(uploaded_file.name).with_suffix('.png').name
        elif image_format == 'JPEG' and image.mode == 'RGB':
            save_options = {'format': 'WEBP', 'lossless': True, 'method': 6}
            if source.info.get('icc_profile'):
                save_options['icc_profile'] = source.info['icc_profile']
            image.save(output, **save_options)
            optimized_name = Path(uploaded_file.name).with_suffix('.webp').name
        else:
            uploaded_file.seek(0)
            return uploaded_file

    optimized_content = output.getvalue()
    uploaded_file.seek(0)
    if len(optimized_content) >= original_size:
        return uploaded_file
    return ContentFile(optimized_content, name=optimized_name)


class MultipleImageInput(forms.FileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            if not data:
                return []
            if any(
                isinstance(uploaded_file, UploadedFile)
                and uploaded_file.size > MAX_IMAGE_SIZE_BYTES
                for uploaded_file in data
            ):
                raise forms.ValidationError("Each photo must be 2 MB or smaller.")
            cleaned_files = [
                forms.ImageField.clean(self, uploaded_file)
                for uploaded_file in data
            ]
        else:
            if (
                isinstance(data, UploadedFile)
                and data.size > MAX_IMAGE_SIZE_BYTES
            ):
                raise forms.ValidationError("Each photo must be 2 MB or smaller.")
            cleaned_file = forms.ImageField.clean(self, data, initial)
            cleaned_files = [cleaned_file] if cleaned_file else []

        cleaned_files = [
            optimize_uploaded_image(uploaded_file)
            for uploaded_file in cleaned_files
        ]
        if any(uploaded_file.size > MAX_IMAGE_SIZE_BYTES for uploaded_file in cleaned_files):
            raise forms.ValidationError("Each photo must be 2 MB or smaller.")
        return cleaned_files


class UserRegistrationForm(forms.ModelForm):
    email = forms.EmailField(required=True)
    accept_terms = forms.BooleanField(required=True)
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'placeholder': 'Choose a strong password'}),
        min_length=6,
        label='Password'
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'password']

    def clean_password(self):
        password = self.cleaned_data['password']
        candidate_user = User(
            username=self.cleaned_data.get('username', ''),
            email=self.cleaned_data.get('email', ''),
        )
        validate_password(password, user=candidate_user)
        return password

    def save(self, commit=True):
        user = super().save(commit=False)
        # প্লেন টেক্সট পাসওয়ার্ডকে হ্যাশ করে সেভ করার জন্য set_password
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


class PlaceForm(forms.ModelForm):
    clear_cover = forms.BooleanField(required=False)
    gallery_images = MultipleImageField(
        required=False,
        widget=MultipleImageInput(attrs={'accept': 'image/*'}),
    )

    class Meta:
        model = Place
        fields = [
            'name', 
            'category', 
            'description', 
            'address', 
            'location', 
            'opening_hours', 
            'phone', 
            'website', 
            'price_range', 
            'latitude', 
            'longitude', 
            'image'
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. Café Bliss'}),
            'category': forms.Select(attrs={'class': 'form-input'}),
            'description': forms.Textarea(attrs={'class': 'form-input', 'rows': 4, 'placeholder': 'Write a short description about this spot...'}),
            'address': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Full street address'}),
            'location': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'City or Neighborhood'}),
            'opening_hours': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. 9:00 AM - 10:00 PM'}),
            'phone': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Contact number'}),
            'website': forms.URLInput(attrs={'class': 'form-input', 'placeholder': 'https://example.com'}),
            'price_range': forms.Select(attrs={'class': 'form-input'}),
            'latitude': forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'e.g. 23.8103'}),
            'longitude': forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'e.g. 90.4125'}),
            'image': forms.FileInput(attrs={'accept': 'image/*'}),
        }

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if isinstance(image, UploadedFile):
            if image.size > MAX_IMAGE_SIZE_BYTES:
                raise forms.ValidationError("Each photo must be 2 MB or smaller.")
            image = optimize_uploaded_image(image)
        return image

    def clean(self):
        cleaned_data = super().clean()
        gallery_images = cleaned_data.get('gallery_images', [])
        current_gallery_count = (
            self.instance.gallery_images.count()
            if self.instance and self.instance.pk
            else 0
        )
        has_uploaded_cover = bool(self.files.get(self.add_prefix('image')))
        if has_uploaded_cover:
            has_cover_image = True
        elif cleaned_data.get('clear_cover'):
            has_cover_image = False
        else:
            has_cover_image = bool(
                self.instance and self.instance.pk and self.instance.image
            )

        total_photo_count = (
            current_gallery_count + len(gallery_images) + int(has_cover_image)
        )
        if gallery_images and total_photo_count > MAX_PLACE_PHOTOS:
            self.add_error(
                'gallery_images',
                f'A place can have up to {MAX_PLACE_PHOTOS} photos total, including its cover. '
                f'This place already has {current_gallery_count + int(has_cover_image)}.',
            )
        return cleaned_data


class MenuItemForm(forms.ModelForm):
    price = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-input',
            'min': '0',
            'step': '0.01',
        }),
    )

    class Meta:
        model = MenuItem
        fields = ['name', 'description', 'price', 'is_available']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-input'}),
            'description': forms.TextInput(attrs={'class': 'form-input'}),
            'is_available': forms.CheckboxInput(attrs={'class': 'h-4 w-4'}),
        }