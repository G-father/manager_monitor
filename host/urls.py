from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views

router = DefaultRouter()
router.register(r'cities', views.CityViewSet, basename='city')
router.register(r'idcs', views.IDCViewSet, basename='idc')
router.register(r'hosts', views.HostViewSet, basename='host')
router.register(r'password-history', views.PasswordHistoryViewSet, basename='password-history')

urlpatterns = [
    path('api/', include(router.urls)),
    path('api/auth/', include('rest_framework.urls', namespace='rest_framework')),

    # 自定义路由
    path('api/cities/<int:pk>/idcs/', views.CityViewSet.as_view({'get': 'get_idcs_in_city'}), name='city-idcs'),
    path('api/idcs/<int:pk>/hosts/', views.IDCViewSet.as_view({'get': 'get_hosts_in_idc'}), name='idc-hosts'),
    path('api/hosts/<int:pk>/change-status/', views.HostViewSet.as_view({'post': 'change_host_status'}),
         name='host-change-status'),
    path('api/hosts/<int:pk>/ping/', views.HostViewSet.as_view({'get': 'ping_host'}), name='host-ping'),
    path('api/hosts/bulk-ping/', views.HostViewSet.as_view({'get': 'bulk_ping_hosts'}), name='bulk-ping'),
    path('api/hosts/ping-summary/', views.HostViewSet.as_view({'get': 'ping_summary'}), name='ping-summary'),
    # 密码管理路由
    path('api/hosts/password/change/', views.HostPasswordViewSet.as_view({'post': 'change_password'}), name='change-password'),
    path('api/hosts/<int:pk>/password/config/', views.HostPasswordViewSet.as_view({'get': 'password_config', 'put': 'password_config'}), name='password-config'),
]