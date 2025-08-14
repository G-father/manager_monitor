import time
import logging
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger('request.timing')


class RequestTimingMiddleware(MiddlewareMixin):
    """统计请求处理时间的中间件"""

    def __init__(self, get_response=None):
        super().__init__(get_response)
        # 配置日志记录器
        self.logger = logging.getLogger('request.timing')
        self.logger.setLevel(logging.INFO)

        # 创建日志处理器（每天一个文件）
        if not self.logger.handlers:
            from logging.handlers import TimedRotatingFileHandler
            handler = TimedRotatingFileHandler(
                'logs/request_timing.logs',
                when='midnight',  # 每天轮换
                backupCount=7,  # 保留7天日志
                encoding='utf-8'
            )
            handler.setFormatter(logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s'
            ))
            self.logger.addHandler(handler)
            self.logger.propagate = False

    def process_request(self, request):
        """在请求开始时记录时间"""
        request._start_time = time.time()
        return None

    def process_response(self, request, response):
        """在响应结束时计算耗时并记录"""
        # 确保请求有开始时间记录
        if hasattr(request, '_start_time'):
            # 计算请求处理时间（毫秒）
            duration = (time.time() - request._start_time) * 1000

            # 将耗时添加到响应头
            response['X-Request-Duration'] = f'{duration:.2f}ms'

            # 构建日志信息
            log_data = {
                'method': request.method,
                'path': request.path,
                'status': response.status_code,
                'duration': f'{duration:.2f}ms',
                'user': request.user.username if request.user.is_authenticated else 'anonymous',
                'ip': self.get_client_ip(request)
            }

            # 根据耗时级别记录日志
            if duration > 1000:  # 超过1秒
                self.logger.warning("慢请求: %s %s - %s (耗时: %s) [用户: %s, IP: %s]",
                                    log_data['method'], log_data['path'],
                                    log_data['status'], log_data['duration'],
                                    log_data['user'], log_data['ip'])
            elif duration > 100:  # 超过100毫秒
                self.logger.info("请求: %s %s - %s (耗时: %s) [用户: %s, IP: %s]",
                                 log_data['method'], log_data['path'],
                                 log_data['status'], log_data['duration'],
                                 log_data['user'], log_data['ip'])
            else:
                self.logger.debug("请求: %s %s - %s (耗时: %s) [用户: %s, IP: %s]",
                                  log_data['method'], log_data['path'],
                                  log_data['status'], log_data['duration'],
                                  log_data['user'], log_data['ip'])

        return response

    def get_client_ip(self, request):
        """获取客户端真实IP地址"""
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0]
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip