from django.urls import re_path

from .views import StudentViewSet

student_list = StudentViewSet.as_view({'get': 'list', 'post': 'create'})
student_detail = StudentViewSet.as_view({'get': 'retrieve', 'patch': 'partial_update'})

# "/?" accepts the URL with or without a trailing slash
urlpatterns = [
    re_path(r'^students/?$', student_list),
    re_path(r'^students/(?P<pk>\d+)/?$', student_detail),
]
