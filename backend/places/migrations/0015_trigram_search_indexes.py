from django.contrib.postgres.indexes import GinIndex
from django.db import migrations, models


INDEXES = (
    ('places_category', 'places_category_name_trgm', 'name'),
    ('places_place', 'places_place_name_trgm', 'name'),
    ('places_place', 'places_place_address_trgm', 'address'),
    ('places_place', 'places_place_location_trgm', 'location'),
)


def create_trigram_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return

    with schema_editor.connection.cursor() as cursor:
        cursor.execute('CREATE EXTENSION IF NOT EXISTS pg_trgm')
        for table, index, field in INDEXES:
            cursor.execute(
                f'CREATE INDEX IF NOT EXISTS "{index}" ON "{table}" '
                f'USING gin ("{field}" gin_trgm_ops)'
            )


def remove_trigram_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return

    with schema_editor.connection.cursor() as cursor:
        for _, index, _ in INDEXES:
            cursor.execute(f'DROP INDEX IF EXISTS "{index}"')


class Migration(migrations.Migration):

    dependencies = [
        ('places', '0014_seed_place_categories'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    create_trigram_indexes,
                    remove_trigram_indexes,
                ),
            ],
            state_operations=[
                migrations.AddIndex(
                    model_name='category',
                    index=GinIndex(
                        fields=['name'],
                        opclasses=['gin_trgm_ops'],
                        name='places_category_name_trgm',
                    ),
                ),
                migrations.AddIndex(
                    model_name='place',
                    index=GinIndex(
                        fields=['name'],
                        opclasses=['gin_trgm_ops'],
                        name='places_place_name_trgm',
                    ),
                ),
                migrations.AddIndex(
                    model_name='place',
                    index=GinIndex(
                        fields=['address'],
                        opclasses=['gin_trgm_ops'],
                        name='places_place_address_trgm',
                    ),
                ),
                migrations.AddIndex(
                    model_name='place',
                    index=GinIndex(
                        fields=['location'],
                        opclasses=['gin_trgm_ops'],
                        name='places_place_location_trgm',
                    ),
                ),
            ],
        ),
    ]
