from django.core.cache import cache
from django.test import TestCase, override_settings


@override_settings(JSH_SITE_PASSWORD="correct horse", JSH_BEHIND_PROXY=False)
class SitePasswordTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_pages_need_the_password(self):
        resp = self.client.get("/mock/")
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith("/login/?next=/mock/"))
        self.assertEqual(self.client.get("/admin/").status_code, 302)  # the admin too
        api = self.client.post("/ai/chat/", "{}", content_type="application/json", HTTP_ACCEPT="*/*")
        self.assertEqual(api.status_code, 401)  # scripts get a clear error, not a login page

    def test_health_check_and_login_page_stay_open(self):
        self.assertEqual(self.client.get("/healthz").content, b"ok")
        self.assertContains(self.client.get("/login/"), "Enter the password")

    def test_right_password_unlocks_and_goes_back(self):
        resp = self.client.post("/login/", {"password": "correct horse", "next": "/mock/"})
        self.assertRedirects(resp, "/mock/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/mock/").status_code, 200)
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/mock/").status_code, 302)

    def test_no_redirect_to_other_sites(self):
        resp = self.client.post("/login/", {"password": "correct horse", "next": "https://evil.example/"})
        self.assertEqual(resp["Location"], "/")

    def test_guessing_is_locked_out(self):
        for _ in range(5):
            self.assertEqual(self.client.post("/login/", {"password": "nope"}).status_code, 401)
        resp = self.client.post("/login/", {"password": "correct horse"})
        self.assertContains(resp, "Too many wrong passwords", status_code=401)

    def test_changing_the_password_signs_everyone_out(self):
        self.client.post("/login/", {"password": "correct horse"})
        with self.settings(JSH_SITE_PASSWORD="a new one"):
            self.assertEqual(self.client.get("/mock/").status_code, 302)


class NoPasswordTests(TestCase):
    def test_without_a_password_nothing_changes(self):
        self.assertEqual(self.client.get("/mock/").status_code, 200)
