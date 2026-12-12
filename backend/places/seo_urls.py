from types import SimpleNamespace
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import path, reverse

from .models import Place


class PublicPageSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return ('home', 'place_list')

    def location(self, item):
        return reverse(item)

    def get_urls(self, page=1, site=None, protocol=None):
        site = SimpleNamespace(
            domain=urlparse(settings.SITE_URL).netloc,
            name='LocalScout',
        )
        return super().get_urls(page=page, site=site, protocol='https')


class ApprovedPlaceSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return Place.objects.filter(is_approved=True).order_by('pk')

    def location(self, place):
        return reverse('place_detail', kwargs={'pk': place.pk})

    def lastmod(self, place):
        return place.created_at

    def get_urls(self, page=1, site=None, protocol=None):
        site = SimpleNamespace(
            domain=urlparse(settings.SITE_URL).netloc,
            name='LocalScout',
        )
        return super().get_urls(page=page, site=site, protocol='https')


def robots_txt(request):
    content = '\n'.join((
        'User-agent: *',
        'Allow: /',
        'Disallow: /admin/',
        'Disallow: /profile/',
        'Disallow: /wishlist/',
        'Disallow: /signup/',
        'Disallow: /login/',
        'Disallow: /verify-otp/',
        f'Sitemap: {settings.SITE_URL}/sitemap.xml',
        '',
    ))
    return HttpResponse(content, content_type='text/plain')


urlpatterns = [
    path(
        'sitemap.xml',
        sitemap,
        {'sitemaps': {
            'pages': PublicPageSitemap,
            'places': ApprovedPlaceSitemap,
        }},
        name='django.contrib.sitemaps.views.sitemap',
    ),
    path('robots.txt', robots_txt, name='robots_txt'),
]
