import json
from urllib.parse import urljoin

from django.conf import settings
from django.utils.safestring import mark_safe


def build_place_structured_data(place, request):
    category_name = place.category.name.strip().casefold() if place.category else ''
    place_type = {
        'restaurant': 'Restaurant',
        'cafe': 'CafeOrCoffeeShop',
        'café': 'CafeOrCoffeeShop',
        'park': 'Park',
    }.get(category_name, 'LocalBusiness')
    listing_url = f"{settings.SITE_URL}{request.path}"
    address = {
        '@type': 'PostalAddress',
        'streetAddress': place.address,
        'addressLocality': place.location,
        'addressCountry': 'IN',
    }
    data = {
        '@context': 'https://schema.org',
        '@type': place_type,
        'name': place.name,
        'description': place.description,
        'url': place.website or listing_url,
        'mainEntityOfPage': listing_url,
        'address': address,
    }

    if place.phone:
        data['telephone'] = place.phone
    if place.image:
        data['image'] = urljoin(f"{settings.SITE_URL}/", place.image.url)
    if place.category:
        data['additionalType'] = place.category.name

    review_count = place.reviews.count()
    if review_count:
        data['aggregateRating'] = {
            '@type': 'AggregateRating',
            'ratingValue': str(place.rating),
            'reviewCount': review_count,
            'bestRating': '5',
            'worstRating': '1',
        }

    serialized = json.dumps(data, ensure_ascii=False)
    serialized = (
        serialized.replace('&', '\\u0026')
        .replace('<', '\\u003C')
        .replace('>', '\\u003E')
        .replace('\u2028', '\\u2028')
        .replace('\u2029', '\\u2029')
    )
    return mark_safe(serialized)
