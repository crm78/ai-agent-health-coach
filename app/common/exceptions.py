"""
统一异常处理
"""
from fastapi import Request, status
from fastapi.responses import JSONResponse


class AppException(Exception):
    """应用自定义异常"""
    def __init__(self, message: str, status_code: int = 400, details: dict = None):
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class ValidationException(AppException):
    """参数验证异常"""
    def __init__(self, message: str, details: dict = None):
        super().__init__(message, status_code=422, details=details)


class AuthenticationException(AppException):
    """认证异常"""
    def __init__(self, message: str = "认证失败"):
        super().__init__(message, status_code=401)


class NotFoundException(AppException):
    """资源不存在异常"""
    def __init__(self, message: str = "资源不存在"):
        super().__init__(message, status_code=404)


class RateLimitException(AppException):
    """限流异常"""
    def __init__(self, message: str = "请求过于频繁，请稍后再试"):
        super().__init__(message, status_code=429)


async def app_exception_handler(request: Request, exc: AppException):
    """应用异常处理器"""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "message": exc.message,
            "details": exc.details,
        }
    )


async def general_exception_handler(request: Request, exc: Exception):
    """通用异常处理器"""
    import traceback
    
    # 记录异常日志
    print(f"[ERROR] Unhandled exception: {exc}")
    traceback.print_exc()
    
    return JSONResponse(
        status_code=500,
        content={
            "ok": False,
            "message": "服务器内部错误",
        }
    )
