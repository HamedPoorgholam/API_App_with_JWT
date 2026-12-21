from . import views
from .views import TaskViewset
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView


router = DefaultRouter()
router.register('task', TaskViewset, basename='task')

urlpatterns = [
    path('', views.health_check, name='health-check'),
    path('health/', views.health_check, name='health-check-explicit'),
    path('viewset', include(router.urls)),
    path('task-list/', views.TaskList.as_view(), name='task-list'),
    path('task-detail/<int:pk>', views.TaskDetail.as_view(), name='task-detail'),
    path('api-auth/', include('rest_framework.urls', namespace='rest_framework')),
    path('api/token/', views.MyTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('register/', views.Registraion, name='register'),
]
