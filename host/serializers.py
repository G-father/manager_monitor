from rest_framework import serializers
from .models import City, IDC, Host, PasswordHistory


class CitySerializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ['id', 'name', 'code', 'description']
        read_only_fields = ['id']



class IDCSerializer(serializers.ModelSerializer):
    city_name = serializers.CharField(source='city.name', read_only=True)
    city_code = serializers.CharField(source='city.code', read_only=True)

    class Meta:
        model = IDC
        fields = [
            'id', 'name', 'city', 'city_name', 'city_code',
            'address', 'contact', 'phone', 'capacity'
        ]
        read_only_fields = ['id']


class HostSerializer(serializers.ModelSerializer):
    idc_name = serializers.CharField(source='idc.name', read_only=True)
    city_name = serializers.CharField(source='idc.city.name', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    # 新增 Ping 状态字段
    last_ping_status = serializers.BooleanField(read_only=True)
    last_ping_time = serializers.DateTimeField(read_only=True)
    ping_response_time = serializers.FloatField(read_only=True)

    class Meta:
        model = Host
        fields = [
            'id', 'hostname', 'ip_address', 'idc', 'idc_name', 'city_name',
            'rack_position', 'os_type', 'os_version', 'cpu_cores',
            'memory_gb', 'disk_gb', 'status', 'status_display',
            'created_at', 'updated_at', 'description','last_ping_status', 'last_ping_time', 'ping_response_time'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at','last_ping_status', 'last_ping_time', 'ping_response_time']

    def validate_hostname(self, value):
        if self.instance:
            if Host.objects.filter(hostname=value).exclude(id=self.instance.id).exists():
                raise serializers.ValidationError("主机名已存在")
        else:
            if Host.objects.filter(hostname=value).exists():
                raise serializers.ValidationError("主机名已存在")
        return value

    def validate_ip_address(self, value):
        if self.instance:
            if Host.objects.filter(ip_address=value).exclude(id=self.instance.id).exists():
                raise serializers.ValidationError("IP地址已存在")
        else:
            if Host.objects.filter(ip_address=value).exists():
                raise serializers.ValidationError("IP地址已存在")
        return value


class HostStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Host.STATUS_CHOICES, required=True)
    host_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=[]
    )

    def validate_host_ids(self, value):
        if len(value) > 100:
            raise serializers.ValidationError("一次最多更新100台主机")
        return value


class HostSearchSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True)
    os_type = serializers.ChoiceField(choices=Host.OS_TYPES, required=False)
    status = serializers.ChoiceField(choices=Host.STATUS_CHOICES, required=False)
    min_cpu = serializers.IntegerField(min_value=1, required=False)
    max_cpu = serializers.IntegerField(min_value=1, required=False)
    min_memory = serializers.IntegerField(min_value=1, required=False)
    max_memory = serializers.IntegerField(min_value=1, required=False)

    def validate(self, data):
        min_cpu = data.get('min_cpu')
        max_cpu = data.get('max_cpu')
        min_memory = data.get('min_memory')
        max_memory = data.get('max_memory')

        if min_cpu is not None and max_cpu is not None:
            if min_cpu > max_cpu:
                raise serializers.ValidationError("最小CPU核心数不能大于最大CPU核心数")

        if min_memory is not None and max_memory is not None:
            if min_memory > max_memory:
                raise serializers.ValidationError("最小内存不能大于最大内存")

        return data


class PasswordHistorySerializer(serializers.ModelSerializer):
    """密码历史序列化器"""
    changed_by_username = serializers.CharField(
        source='changed_by.username',
        read_only=True,
        allow_null=True
    )

    class Meta:
        model = PasswordHistory
        fields = [
            'id', 'host', 'changed_at', 'changed_by',
            'changed_by_username', 'success', 'error_message'
        ]
        read_only_fields = fields
        extra_kwargs = {
            'password': {'write_only': True}  # 密码字段只写不返回
        }


class HostPasswordConfigSerializer(serializers.ModelSerializer):
    """主机密码配置序列化器"""

    class Meta:
        model = Host
        fields = [
            'id', 'password_change_enabled',
            'last_password_change', 'password_change_interval',
            'ssh_user', 'ssh_port'
        ]

    def validate_password_change_interval(self, value):
        if value < 1 or value > 168:
            raise serializers.ValidationError("密码修改间隔必须在1-168小时之间")
        return value


class ChangePasswordSerializer(serializers.Serializer):
    """修改密码请求序列化器"""
    host_id = serializers.IntegerField()
    force = serializers.BooleanField(default=False)

    def validate_host_id(self, value):
        try:
            host = Host.objects.get(id=value)
        except Host.DoesNotExist:
            raise serializers.ValidationError("主机不存在")
        return value