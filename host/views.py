import concurrent

from rest_framework import viewsets, filters, status,mixins
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Count, Sum, Q
from .models import City, IDC, Host, PasswordHistory
from .serializers import (
    CitySerializer,
    IDCSerializer,
    HostSerializer,
    HostStatusSerializer,
    HostSearchSerializer,
    PasswordHistorySerializer, HostPasswordConfigSerializer, ChangePasswordSerializer)
import ping3
import datetime
from concurrent.futures import ThreadPoolExecutor
import logging
from .task import change_password_for_host


# 设置日志
logger = logging.getLogger(__name__)


class CityViewSet(viewsets.ModelViewSet):
    queryset = City.objects.all().order_by('name')
    serializer_class = CitySerializer
    filter_backends = [filters.SearchFilter, DjangoFilterBackend]
    search_fields = ['name', 'code']
    filterset_fields = ['name']

    @action(detail=True, methods=['get'], url_path='idcs')
    def get_idcs_in_city(self, request, pk=None):
        city = self.get_object()
        idcs = IDC.objects.filter(city=city).order_by('name')
        serializer = IDCSerializer(idcs, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=False, methods=['get'], url_path='stats')
    def city_stats(self, request):
        cities = City.objects.annotate(
            idc_count=Count('idc', distinct=True),
            host_count=Count('idc__host', distinct=True)
        ).order_by('name')

        data = []
        for city in cities:
            data.append({
                'id': city.id,
                'name': city.name,
                'code': city.code,
                'idc_count': city.idc_count,
                'host_count': city.host_count
            })

        return Response(data)


class IDCViewSet(viewsets.ModelViewSet):
    queryset = IDC.objects.all().order_by('name')
    serializer_class = IDCSerializer
    filter_backends = [filters.SearchFilter, DjangoFilterBackend]
    search_fields = ['name', 'address', 'contact', 'city__name']
    filterset_fields = ['city', 'name']

    @action(detail=True, methods=['get'], url_path='hosts')
    def get_hosts_in_idc(self, request, pk=None):
        idc = self.get_object()
        hosts = Host.objects.filter(idc=idc).order_by('-created_at')
        serializer = HostSerializer(hosts, many=True, context={'request': request})
        return Response(serializer.data)

    @action(detail=True, methods=['get'], url_path='stats')
    def idc_stats(self, request, pk=None):
        idc = self.get_object()

        os_stats = Host.objects.filter(idc=idc).values('os_type').annotate(
            count=Count('id')
        ).order_by('-count')

        status_stats = Host.objects.filter(idc=idc).values('status').annotate(
            count=Count('id')
        ).order_by('-count')

        resource_stats = Host.objects.filter(idc=idc).aggregate(
            total_cpu=Sum('cpu_cores'),
            total_memory=Sum('memory_gb'),
            total_disk=Sum('disk_gb')
        )

        data = {
            'id': idc.id,
            'name': idc.name,
            'city': idc.city.name,
            'os_distribution': list(os_stats),
            'status_distribution': list(status_stats),
            'total_hosts': Host.objects.filter(idc=idc).count(),
            'resource_summary': resource_stats
        }

        return Response(data)


class HostViewSet(viewsets.ModelViewSet):
    queryset = Host.objects.all().order_by('-created_at')
    serializer_class = HostSerializer
    filter_backends = [filters.SearchFilter, DjangoFilterBackend]
    search_fields = ['hostname', 'ip_address', 'os_type', 'os_version', 'idc__name']
    filterset_fields = ['idc', 'os_type', 'status', 'idc__city']

    def get_queryset(self):
        queryset = super().get_queryset()
        return queryset.select_related('idc__city')

    @action(detail=False, methods=['post'], url_path='bulk-update-status')
    def bulk_update_status(self, request):
        serializer = HostStatusSerializer(data=request.data)
        if serializer.is_valid():
            host_ids = serializer.validated_data['host_ids']
            new_status = serializer.validated_data['status']

            updated = Host.objects.filter(id__in=host_ids).update(status=new_status)

            return Response({
                'message': '成功更新 {} 台主机状态为 {}'.format(updated, new_status),
                'updated_count': updated
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get'], url_path='search')
    def advanced_search(self, request):
        serializer = HostSearchSerializer(data=request.query_params)
        if serializer.is_valid():
            query = Q()

            search_term = serializer.validated_data.get('q')
            if search_term:
                query &= Q(hostname__icontains=search_term) | Q(ip_address__icontains=search_term)

            os_type = serializer.validated_data.get('os_type')
            if os_type:
                query &= Q(os_type=os_type)

            statusc = serializer.validated_data.get('status')
            if statusc:
                query &= Q(status=statusc)

            min_cpu = serializer.validated_data.get('min_cpu')
            if min_cpu is not None:
                query &= Q(cpu_cores__gte=min_cpu)

            max_cpu = serializer.validated_data.get('max_cpu')
            if max_cpu is not None:
                query &= Q(cpu_cores__lte=max_cpu)

            min_memory = serializer.validated_data.get('min_memory')
            if min_memory is not None:
                query &= Q(memory_gb__gte=min_memory)

            max_memory = serializer.validated_data.get('max_memory')
            if max_memory is not None:
                query &= Q(memory_gb__lte=max_memory)

            hosts = Host.objects.filter(query).select_related('idc__city')
            page = self.paginate_queryset(hosts)
            if page is not None:
                serializer = HostSerializer(page, many=True, context={'request': request})
                return self.get_paginated_response(serializer.data)

            serializer = HostSerializer(hosts, many=True, context={'request': request})
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['post'], url_path='change-status')
    def change_host_status(self, request, pk=None):
        host = self.get_object()
        serializer = HostStatusSerializer(data=request.data)
        if serializer.is_valid():
            new_status = serializer.validated_data['status']
            host.status = new_status
            host.save()
            return Response({
                'message': '主机 {} 状态已更新为 {}'.format(host.hostname, new_status),
                'status': new_status
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=False, methods=['get'], url_path='summary')
    def host_summary(self, request):
        os_stats = Host.objects.values('os_type').annotate(
            count=Count('id'),
            total_cpu=Sum('cpu_cores'),
            avg_memory=Sum('memory_gb') / Count('id'),
            total_disk=Sum('disk_gb')
        ).order_by('-count')

        status_stats = Host.objects.values('status').annotate(
            count=Count('id')
        ).order_by('-count')

        city_stats = City.objects.annotate(
            host_count=Count('idc__host')
        ).filter(host_count__gt=0).order_by('-host_count')

        total_stats = Host.objects.aggregate(
            total_hosts=Count('id'),
            total_cpu=Sum('cpu_cores'),
            total_memory=Sum('memory_gb'),
            total_disk=Sum('disk_gb')
        )

        return Response({
            'os_distribution': list(os_stats),
            'status_distribution': list(status_stats),
            'city_distribution': [
                {
                    'city_id': city.id,
                    'city_name': city.name,
                    'host_count': city.host_count
                } for city in city_stats
            ],
            'total_summary': total_stats
        })

    @action(detail=True, methods=['get'], url_path='ping')
    def ping_host(self, request, pk=None):
        """探测单个主机的Ping状态"""
        host = self.get_object()

        try:
            # 设置超时时间为2秒
            response_time = ping3.ping(host.ip_address, timeout=2, unit='ms')

            if response_time is not None and response_time is not False:
                # 更新主机状态
                host.update_ping_status(True, response_time)
                return Response({
                    'status': 'reachable',
                    'response_time': f"{response_time:.2f} ms",
                    'message': f"主机 {host.hostname} ({host.ip_address}) 可达"
                })
            else:
                # 更新主机状态
                host.update_ping_status(False)
                return Response({
                    'status': 'unreachable',
                    'response_time': None,
                    'message': f"主机 {host.hostname} ({host.ip_address}) 不可达"
                }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.error(f"Ping主机 {host.ip_address} 失败: {str(e)}")
            # 更新主机状态
            host.update_ping_status(False)
            return Response({
                'status': 'error',
                'message': f"Ping探测失败: {str(e)}"
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['get'], url_path='bulk-ping')
    def bulk_ping_hosts(self, request):
        """批量探测主机的Ping状态"""
        # 获取查询参数
        host_ids = request.query_params.get('host_ids', '')

        if not host_ids:
            return Response({
                'error': '缺少host_ids参数'
            }, status=status.HTTP_400_BAD_REQUEST)

        try:
            # 解析主机ID列表
            host_id_list = [int(id) for id in host_ids.split(',')]
        except ValueError:
            return Response({
                'error': 'host_ids参数格式错误，应为逗号分隔的整数列表'
            }, status=status.HTTP_400_BAD_REQUEST)

        # 限制一次最多探测100台主机
        if len(host_id_list) > 100:
            return Response({
                'error': '一次最多探测100台主机'
            }, status=status.HTTP_400_BAD_REQUEST)

        # 获取主机对象
        hosts = Host.objects.filter(id__in=host_id_list)

        # 如果没有找到主机
        if not hosts.exists():
            return Response({
                'error': '未找到指定的主机'
            }, status=status.HTTP_404_NOT_FOUND)

        # 使用线程池并行执行Ping操作
        results = []
        with ThreadPoolExecutor(max_workers=20) as executor:
            # 为每个主机创建Ping任务
            ping_tasks = {executor.submit(self._ping_single_host, host): host for host in hosts}

            # 收集结果
            for future in concurrent.futures.as_completed(ping_tasks):
                host = ping_tasks[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error(f"Ping主机 {host.ip_address} 时出错: {str(e)}")
                    results.append({
                        'host_id': host.id,
                        'hostname': host.hostname,
                        'ip_address': host.ip_address,
                        'status': 'error',
                        'response_time': None,
                        'message': f"Ping探测失败: {str(e)}"
                    })

        return Response({
            'count': len(results),
            'results': results
        })

    def _ping_single_host(self, host):
        """执行单个主机的Ping探测"""
        try:
            # 设置超时时间为2秒
            response_time = ping3.ping(host.ip_address, timeout=2, unit='ms')

            if response_time is not None and response_time is not False:
                # 更新主机状态
                host.update_ping_status(True, response_time)
                return {
                    'host_id': host.id,
                    'hostname': host.hostname,
                    'ip_address': host.ip_address,
                    'status': 'reachable',
                    'response_time': f"{response_time:.2f} ms",
                    'message': f"主机 {host.hostname} ({host.ip_address}) 可达"
                }
            else:
                # 更新主机状态
                host.update_ping_status(False)
                return {
                    'host_id': host.id,
                    'hostname': host.hostname,
                    'ip_address': host.ip_address,
                    'status': 'unreachable',
                    'response_time': None,
                    'message': f"主机 {host.hostname} ({host.ip_address}) 不可达"
                }

        except Exception as e:
            logger.error(f"Ping主机 {host.ip_address} 失败: {str(e)}")
            # 更新主机状态
            host.update_ping_status(False)
            return {
                'host_id': host.id,
                'hostname': host.hostname,
                'ip_address': host.ip_address,
                'status': 'error',
                'response_time': None,
                'message': f"Ping探测失败: {str(e)}"
            }

    @action(detail=False, methods=['get'], url_path='ping-summary')
    def ping_summary(self, request):
        """获取所有主机的Ping状态摘要"""
        # 获取主机总数
        total_hosts = Host.objects.count()

        # 统计可达主机数量
        reachable_hosts = Host.objects.filter(last_ping_status=True).count()

        # 统计不可达主机数量
        unreachable_hosts = Host.objects.filter(last_ping_status=False).count()

        # 从未探测过的主机
        never_pinged = Host.objects.filter(last_ping_time__isnull=True).count()

        # 最近探测时间超过1天的主机
        one_day_ago = datetime.datetime.now() - datetime.timedelta(days=1)
        stale_ping = Host.objects.filter(last_ping_time__lt=one_day_ago).count()


        return Response({
            'total_hosts': total_hosts,
            'reachable_hosts': reachable_hosts,
            'unreachable_hosts': unreachable_hosts,
            'never_pinged': never_pinged,
            'stale_ping': stale_ping,
            'reachable_percentage': (reachable_hosts / total_hosts * 100) if total_hosts > 0 else 0,
            'last_updated': datetime.datetime.now().isoformat()
        })


class PasswordHistoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet
):
    """密码历史视图集"""
    permission_classes = [IsAuthenticated]
    serializer_class = PasswordHistorySerializer
    queryset = PasswordHistory.objects.all().order_by('-changed_at')
    filterset_fields = ['host', 'success']

    def get_queryset(self):
        # 只返回当前用户有权访问的主机历史记录
        # (实际应用中应根据权限过滤)
        return super().get_queryset()

    @action(detail=True, methods=['get'], url_path='password')
    def get_password(self, request, pk=None):
        """获取历史密码（需要特殊权限）"""
        # 在实际应用中，这里应该检查用户权限
        history = self.get_object()

        if not history.success:
            return Response({
                'error': '此历史记录没有保存密码'
            }, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'password': history.password
        })


class HostPasswordViewSet(viewsets.GenericViewSet):
    """主机密码管理视图集"""
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['post'], url_path='change')
    def change_password(self, request):
        """手动触发修改主机密码"""
        serializer = ChangePasswordSerializer(data=request.data)
        if serializer.is_valid():
            host_id = serializer.validated_data['host_id']
            force = serializer.validated_data['force']

            # 立即执行密码修改任务
            result = change_password_for_host.delay(host_id)

            return Response({
                'task_id': result.id,
                'message': '密码修改任务已启动'
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=['get', 'put'], url_path='config')
    def password_config(self, request, pk=None):
        """获取或更新主机密码配置"""
        host = self.get_object()

        if request.method == 'GET':
            serializer = HostPasswordConfigSerializer(host)
            return Response(serializer.data)

        elif request.method == 'PUT':
            serializer = HostPasswordConfigSerializer(host, data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)