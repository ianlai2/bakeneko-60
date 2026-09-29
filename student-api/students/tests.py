import json

from django.test import TestCase

SAM = {
    "first_name": "Sam",
    "last_name": "Evans",
    "date_of_birth": "2010-05-01",
    "grade": 8,
    "phone": "+11111111111",
    "email": "sam@email.com",
}
ALEX = {
    "first_name": "Alex",
    "last_name": "Davies",
    "date_of_birth": "2010-03-15",
    "grade": 8,
    "phone": "+11111112222",
    "email": "alex@email.com",
}
SAM_UPDATED = {
    "first_name": "Sam",
    "last_name": "Evans",
    "date_of_birth": "2010-05-01",
    "grade": 9,
    "phone": "+11111111000",
    "email": "sam.updated@email.com",
}


class StudentApiTests(TestCase):
    def post(self, url, data):
        return self.client.post(url, json.dumps(data), content_type="application/json")

    def patch(self, url, data):
        return self.client.patch(url, json.dumps(data), content_type="application/json")

    def test_post_assigns_sequential_ids(self):
        res = self.post("/students/", SAM)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json(), {"id": 1, **SAM})

        res = self.post("/students", ALEX)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json(), {"id": 2, **ALEX})

    def test_get_all_ordered_by_id(self):
        self.post("/students", SAM)
        self.post("/students", ALEX)
        for url in ("/students", "/students/"):
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json(), [{"id": 1, **SAM}, {"id": 2, **ALEX}])

    def test_get_all_empty(self):
        res = self.client.get("/students")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), [])

    def test_get_one(self):
        self.post("/students", SAM)
        for url in ("/students/1", "/students/1/"):
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json(), {"id": 1, **SAM})

    def test_get_one_missing_is_404(self):
        for url in ("/students/1", "/students/1/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_patch_updates_record(self):
        self.post("/students", SAM)
        res = self.patch("/students/1", SAM_UPDATED)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"id": 1, **SAM_UPDATED})
        self.assertEqual(self.client.get("/students/1/").json(), {"id": 1, **SAM_UPDATED})

    def test_patch_with_trailing_slash(self):
        self.post("/students/", SAM)
        res = self.patch("/students/1/", {"grade": 10})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"id": 1, **SAM, "grade": 10})

    def test_patch_missing_is_404(self):
        for url in ("/students/1", "/students/1/"):
            with self.subTest(url=url):
                self.assertEqual(self.patch(url, SAM_UPDATED).status_code, 404)

    def test_ids_restart_for_each_test(self):
        res = self.post("/students", ALEX)
        self.assertEqual(res.json()["id"], 1)

    def test_unlisted_methods_are_rejected(self):
        self.post("/students", SAM)
        self.assertEqual(self.client.delete("/students/1").status_code, 405)
        self.assertEqual(self.client.put("/students/1", json.dumps(SAM), content_type="application/json").status_code, 405)
