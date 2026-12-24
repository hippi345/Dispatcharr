"""Movies reconcile when a provider starts or stops sending TMDB ids (issue #2107)."""

from django.test import TestCase
from django.utils import timezone

from apps.m3u.models import M3UAccount
from apps.vod.models import M3UMovieRelation, Movie, M3UVODCategoryRelation, VODCategory
from apps.vod.tasks import process_movie_batch


class MovieTmdbIdentityReconcileTests(TestCase):
    def setUp(self):
        self.account = M3UAccount.objects.create(
            name="TMDB reconcile provider",
            server_url="http://example.com",
            username="user",
            password="pass",
            account_type=M3UAccount.Types.XC,
            is_active=True,
            custom_properties={"enable_vod": True},
        )
        self.category = VODCategory.objects.create(
            name="Reconcile Movies",
            category_type="movie",
        )
        self.cat_relation = M3UVODCategoryRelation.objects.create(
            category=self.category,
            m3u_account=self.account,
            enabled=True,
        )
        self.categories = {
            "10": self.category,
            "__uncategorized__": self.category,
        }
        self.relations = {self.category.id: self.cat_relation}
        self.scan_start = timezone.now()

    def _row(self, **overrides):
        row = {
            "stream_id": 4242,
            "name": "Reconcile Test Film (2020)",
            "category_id": "10",
            "container_extension": "mp4",
            "genre": "Drama",
        }
        row.update(overrides)
        return row

    def _sync(self, **row_overrides):
        process_movie_batch(
            self.account,
            [self._row(**row_overrides)],
            self.categories,
            self.relations,
            scan_start_time=self.scan_start,
        )

    def test_tmdb_id_appears_and_disappears_without_duplicating_movie(self):
        self._sync()
        movie = Movie.objects.get()
        first_id = movie.id
        self.assertIsNone(movie.tmdb_id)
        self.assertEqual(movie.genre, "Drama")

        self._sync(tmdb_id="550101")
        self.assertEqual(Movie.objects.count(), 1)
        movie.refresh_from_db()
        self.assertEqual(movie.id, first_id)
        self.assertEqual(movie.tmdb_id, "550101")

        # Provider omits TMDB again: reconcile by name+year, do not mint a second row.
        # Sparse list rows do not clear a stored TMDB id (see should_apply_provider_list_field).
        self._sync()
        self.assertEqual(Movie.objects.count(), 1)
        movie.refresh_from_db()
        self.assertEqual(movie.id, first_id)
        self.assertEqual(movie.tmdb_id, "550101")

        relation = M3UMovieRelation.objects.get(m3u_account=self.account, stream_id=4242)
        self.assertEqual(relation.movie_id, first_id)