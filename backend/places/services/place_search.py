from django.db import connection
from django.db.models import F, Q


def filter_places_by_query(places, query):
    query = query.strip()
    if not query:
        return places

    exact_matches = places.filter(
        Q(name__icontains=query)
        | Q(description__icontains=query)
        | Q(address__icontains=query)
        | Q(location__icontains=query)
        | Q(category__name__icontains=query)
    )
    if exact_matches.exists() or connection.vendor != 'postgresql' or len(query) < 3:
        return exact_matches

    from django.contrib.postgres.search import TrigramSimilarity
    from django.db.models.functions import Greatest

    return (
        places.filter(
            Q(name__trigram_similar=query)
            | Q(address__trigram_similar=query)
            | Q(location__trigram_similar=query)
            | Q(category__name__trigram_similar=query)
        )
        .annotate(
            search_similarity=Greatest(
                TrigramSimilarity('name', query),
                TrigramSimilarity('address', query),
                TrigramSimilarity('location', query),
                TrigramSimilarity('category__name', query),
            )
        )
        .order_by(F('search_similarity').desc(), '-created_at')
    )
