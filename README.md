# LocalScout

### Discover local cafes, restaurants, parks, and neighborhood gems.

[![Live site](https://img.shields.io/badge/Live-localscout.shop-f97316?style=for-the-badge)](https://localscout.shop/)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2-092E20?style=flat-square&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Hosted on Render](https://img.shields.io/badge/Hosted%20on-Render-46E3B7?style=flat-square&logo=render&logoColor=111827)](https://render.com/)

LocalScout is a community-powered directory for finding and sharing places around Nadia, West Bengal. Visitors can explore approved listings, check practical details, and use community ratings to discover somewhere new.

**Live website:** [localscout.shop](https://localscout.shop/)

## What you can do

- Browse approved places by name, category, or location.
- Search with typo-tolerant matching when the app is using PostgreSQL.
- Open a place page with photos, address, opening hours, contact details, map directions, menu, and reviews.
- Create an account with email OTP verification or sign in with Google when configured.
- Save places to a personal wishlist and leave a rating or review.
- Let place owners add and manage listings, menus, cover photos, and gallery photos.
- Help search engines discover public pages through a sitemap, robots.txt, canonical URLs, and place structured data.

## Built with

| Area | Technologies |
| --- | --- |
| Application | Python 3.13, Django 5.2 |
| Database | PostgreSQL in production; SQLite for local development |
| Frontend | Django templates, HTML, Tailwind CSS, JavaScript |
| Images | Cloudinary in production, Pillow for image validation and optimization |
| Authentication | Django authentication, django-axes, email OTP, optional Google sign-in |
| Email | Resend |
| Deployment | Render, Gunicorn, WhiteNoise |

## Run locally

### Requirements

- Python 3.13
- Git

### Setup

```bash
git clone https://github.com/00dep/LocalScout.git
cd LocalScout
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

Install dependencies and create your local environment file:

```bash
pip install -r backend/requirements.txt
```

Copy `.env.example` to `.env`:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Then set at least these values in `.env`:

```dotenv
DJANGO_DEBUG=True
DJANGO_SECRET=replace-with-a-long-random-secret
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
```

Start the application:

```bash
python manage.py migrate
python manage.py runserver
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

For local development, SQLite is used when `DATABASE_URL` is empty. Email OTP is shown in the development flow if a working Resend API key is not configured. Google sign-in and Cloudinary uploads need their own credentials; do not commit secrets or put them in issues or screenshots.

## Tests and checks

Run these commands from the repository root:

```bash
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

## Search engine endpoints

- [Sitemap](https://localscout.shop/sitemap.xml)
- [robots.txt](https://localscout.shop/robots.txt)

The sitemap includes the home page, Explore page, and approved place listings. Search engine indexing and ranking are controlled by Google and are not guaranteed.

## Deployment

The Render Blueprint is defined in [`render.yaml`](render.yaml). Production requires environment variables for the Django secret, allowed hosts, database, Cloudinary, and Resend email sender. See [`RENDER_DEPLOY.md`](RENDER_DEPLOY.md) for deployment setup and admin bootstrapping guidance.

## Contributing

Bug reports and focused improvements are welcome. Before opening a pull request, run the tests and Django checks above. Please do not include private user data, credentials, or real account/session dumps in fixtures.
