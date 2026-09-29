# Student records REST API (Django REST Framework)

The solution lives in `students/serializers.py`, `students/views.py` and `students/urls.py`, plus the `include` in `app/urls.py`. The `Student` model stands in for the scaffold's existing model.

| Method | URL | Result |
| --- | --- | --- |
| POST | `/students` | 201, the created record; ids start at 1 |
| GET | `/students` | 200, all records ordered by id |
| GET | `/students/<id>` | 200, or 404 if the id doesn't exist |
| PATCH | `/students/<id>` | 200, the updated record, or 404 |

Every route works with or without a trailing slash.

```sh
pip install -r requirements.txt
python manage.py test students
```
