import datetime
import secrets
import string

from django.utils import timezone
from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator

class City(models.Model):
    name = models.CharField(max_length=50, unique=True, verbose_name="城市名称")
    code = models.CharField(max_length=10, unique=True, verbose_name="城市代码")
    description = models.TextField(blank=True, null=True, verbose_name="描述")

    class Meta:
        verbose_name = "城市"
        verbose_name_plural = "城市管理"
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.code})"


class IDC(models.Model):
    name = models.CharField(max_length=100, verbose_name="机房名称")
    city = models.ForeignKey(City, on_delete=models.CASCADE, verbose_name="所在城市")
    address = models.CharField(max_length=200, verbose_name="详细地址")
    contact = models.CharField(max_length=100, verbose_name="联系人")
    phone = models.CharField(max_length=20, blank=True, null=True, verbose_name="联系电话")
    capacity = models.PositiveIntegerField(default=0, verbose_name="机柜容量")

    class Meta:
        verbose_name = "机房"
        verbose_name_plural = "机房管理"
        ordering = ['name']
        unique_together = [['name', 'city']]

    def __str__(self):
        return f"{self.name} - {self.city.name}"


class Host(models.Model):
    OS_TYPES = [
        ('linux', 'Linux'),
        ('windows', 'Windows Server'),
        ('centos', 'CentOS'),
        ('ubuntu', 'Ubuntu'),
        ('debian', 'Debian'),
        ('other', 'Other'),
    ]

    STATUS_CHOICES = [
        ('active', '运行中'),
        ('stopped', '已停止'),
        ('maintenance', '维护中'),
        ('decommissioned', '已下线'),
    ]

    hostname = models.CharField(max_length=100, unique=True, verbose_name="主机名")
    ip_address = models.GenericIPAddressField(unique=True, verbose_name="IP地址")
    idc = models.ForeignKey(IDC, on_delete=models.CASCADE, verbose_name="所在机房")
    rack_position = models.CharField(max_length=20, blank=True, null=True, verbose_name="机架位置")
    os_type = models.CharField(max_length=20, choices=OS_TYPES, verbose_name="操作系统")
    os_version = models.CharField(max_length=50, blank=True, null=True, verbose_name="系统版本")
    cpu_cores = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        verbose_name="CPU核心数"
    )
    memory_gb = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        verbose_name="内存(GB)"
    )
    disk_gb = models.PositiveIntegerField(
        default=20,
        validators=[MinValueValidator(1)],
        verbose_name="磁盘(GB)"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='active',
        verbose_name="状态"
    )
    last_ping_status = models.BooleanField(
        default=False,
        verbose_name="最后一次Ping状态"
    )
    last_ping_time = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="最后一次Ping时间"
    )
    ping_response_time = models.FloatField(
        blank=True,
        null=True,
        verbose_name="Ping响应时间(ms)"
    )
    # 密码策略字段
    password_change_enabled = models.BooleanField(
        default=False,
        verbose_name="启用自动密码修改"
    )
    last_password_change = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="最后一次密码修改时间"
    )
    password_change_interval = models.PositiveIntegerField(
        default=8,
        validators=[MinValueValidator(1), MaxValueValidator(168)],
        verbose_name="密码修改间隔(小时)"
    )

    # SSH 连接信息 (加密存储)
    ssh_user = models.CharField(
        max_length=50,
        default='root',
        verbose_name="SSH用户名"
    )
    ssh_port = models.PositiveIntegerField(
        default=22,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
        verbose_name="SSH端口"
    )

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")
    description = models.TextField(blank=True, null=True, verbose_name="描述")

    class Meta:
        verbose_name = "主机"
        verbose_name_plural = "主机管理"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.hostname} ({self.ip_address}) - {self.get_os_type_display()}"

    def update_ping_status(self, status, response_time=None):
        """更新主机的Ping状态"""
        self.last_ping_status = status
        self.last_ping_time = datetime.datetime.now()
        self.ping_response_time = response_time
        self.save()

    def requires_password_change(self):
        """检查是否需要修改密码"""
        if not self.password_change_enabled:
            return False

        if not self.last_password_change:
            return True

        next_change = self.last_password_change + datetime.timedelta(
            hours=self.password_change_interval
        )
        return timezone.now() > next_change

    @staticmethod
    def generate_random_password(length=24):
        """生成随机强密码"""
        alphabet = string.ascii_letters + string.digits + string.punctuation
        # 移除容易混淆的字符
        ambiguous_chars = 'lI1O0{}[]()/\'"`~,;:.<>'
        alphabet = ''.join(c for c in alphabet if c not in ambiguous_chars)

        while True:
            password = ''.join(secrets.choice(alphabet) for _ in range(length))
            # 确保密码包含大写、小写、数字和特殊字符
            if (any(c.islower() for c in password)) and \
                    (any(c.isupper() for c in password)) and \
                     (any(c.isdigit() for c in password)) and \
                      (any(c in string.punctuation for c in password)):
                return password


class PasswordHistory(models.Model):
    """密码修改历史记录"""
    host = models.ForeignKey(
        Host,
        on_delete=models.CASCADE,
        related_name='password_history',
        verbose_name="主机"
    )
    changed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="修改时间"
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="修改人"
    )
    password = models.CharField(
        max_length=255,
        verbose_name="密码"
    )
    success = models.BooleanField(
        default=False,
        verbose_name="是否成功"
    )
    error_message = models.TextField(
        blank=True,
        null=True,
        verbose_name="错误信息"
    )

    class Meta:
        verbose_name = "密码历史"
        verbose_name_plural = "密码修改历史"
        ordering = ['-changed_at']

    def __str__(self):
        return f"{self.host.hostname} @ {self.changed_at.strftime('%Y-%m-%d %H:%M')}"


