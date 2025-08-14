import paramiko
import logging
from io import StringIO
from django.utils import timezone
from host.models import PasswordHistory
from django.conf import settings
import traceback

logger = logging.getLogger(__name__)


class SSHPasswordManager:
    def __init__(self, host, private_key=None, password=None):
        self.host = host
        self.private_key = private_key
        self.password = password
        self.ssh = None
        self.sftp = None

    def connect(self):
        """建立 SSH 连接"""
        try:
            self.ssh = paramiko.SSHClient()
            self.ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

            # 使用密钥认证
            if self.private_key:
                key = paramiko.RSAKey.from_private_key(StringIO(self.private_key))
                self.ssh.connect(
                    hostname=self.host.ip_address,
                    port=self.host.ssh_port,
                    username=self.host.ssh_user,
                    pkey=key,
                    timeout=15
                )
            # 使用密码认证
            elif self.password:
                self.ssh.connect(
                    hostname=self.host.ip_address,
                    port=self.host.ssh_port,
                    username=self.host.ssh_user,
                    password=self.password,
                    timeout=15
                )
            else:
                raise ValueError("必须提供私钥或密码进行认证")

            return True
        except Exception as e:
            logger.error(f"SSH连接失败 ({self.host.hostname}): {str(e)}")
            return False

    def change_root_password(self, new_password):
        """修改 root 密码"""
        if not self.ssh:
            if not self.connect():
                return False

        try:
            # 检查是否已经是 root 用户
            if self.host.ssh_user != 'root':
                # 使用 sudo 修改 root 密码
                command = f"echo 'root:{new_password}' | sudo chpasswd"
            else:
                # 直接修改 root 密码
                command = f"echo 'root:{new_password}' | chpasswd"

            stdin, stdout, stderr = self.ssh.exec_command(command)
            exit_status = stdout.channel.recv_exit_status()

            if exit_status == 0:
                logger.info(f"成功修改 {self.host.hostname} 的 root 密码")
                return True
            else:
                error = stderr.read().decode().strip()
                logger.error(f"修改密码失败 ({self.host.hostname}): {error}")
                return False
        except Exception as e:
            logger.error(f"修改密码时出错 ({self.host.hostname}): {str(e)}")
            return False
        finally:
            self.disconnect()

    def disconnect(self):
        """关闭 SSH 连接"""
        if self.ssh:
            self.ssh.close()
            self.ssh = None

    @staticmethod
    def change_host_password(host, user=None):
        """修改指定主机的密码并记录历史"""
        from host.models import Host
        from django.contrib.auth import get_user_model
        User = get_user_model()

        # 生成新密码
        new_password = Host.generate_random_password()

        # 获取 SSH 私钥 (从安全存储中获取)
        private_key = settings.SSH_PRIVATE_KEY  # 实际应用中应从安全存储获取

        # 创建密码管理器
        manager = SSHPasswordManager(host, private_key=private_key)

        # 尝试修改密码
        success = manager.change_root_password(new_password)

        # 记录密码修改历史
        password_history = PasswordHistory(
            host=host,
            changed_by=user,
            password=new_password if success else '',  # 成功才记录密码
            success=success
        )

        if not success:
            password_history.error_message = "密码修改失败"

        password_history.save()

        # 更新主机状态
        if success:
            host.last_password_change = timezone.now()
            host.save()

        return success, new_password