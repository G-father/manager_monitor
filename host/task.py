from celery import shared_task
from django.utils import timezone
from .models import Host
from .utils.password_manager import SSHPasswordManager
import logging

logger = logging.getLogger(__name__)


@shared_task
def change_passwords_for_all_hosts():
    """为所有启用自动修改的主机修改密码"""
    hosts = Host.objects.filter(password_change_enabled=True)
    logger.info(f"开始自动密码修改任务，共 {hosts.count()} 台主机")

    results = {'success': 0, 'failed': 0}

    for host in hosts:
        if host.requires_password_change():
            logger.info(f"正在修改 {host.hostname} 的密码...")
            success, _ = SSHPasswordManager.change_host_password(host)

            if success:
                results['success'] += 1
            else:
                results['failed'] += 1
        else:
            logger.info(f"主机 {host.hostname} 不需要修改密码")

    logger.info(f"密码修改任务完成: 成功 {results['success']} 台, 失败 {results['failed']} 台")
    return results


@shared_task
def change_password_for_host(host_id):
    """为指定主机修改密码"""
    from .models import Host
    try:
        host = Host.objects.get(id=host_id)
        if host.password_change_enabled:
            logger.info(f"手动触发修改 {host.hostname} 的密码")
            success, password = SSHPasswordManager.change_host_password(host)
            return {
                'success': success,
                'host_id': host.id,
                'hostname': host.hostname,
                'password': password if success else None
            }
        else:
            logger.warning(f"主机 {host.hostname} 未启用自动密码修改")
            return {
                'success': False,
                'message': '自动密码修改未启用'
            }
    except Host.DoesNotExist:
        logger.error(f"找不到ID为 {host_id} 的主机")
        return {
            'success': False,
            'message': '主机不存在'
        }