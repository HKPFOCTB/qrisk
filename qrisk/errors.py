"""统一异常基类（v0.4 S2）。

外部集成方可以用一条 ``except QRiskError`` 兜住 qrisk 自身的错误，而不会
误捕 requests / SQLite 等第三方异常。既有异常保持 ``ValueError`` /
``RuntimeError`` 多重继承，v0.3 及更早的 ``except ValueError`` 代码不受影响。

本模块刻意**不导入任何其他 qrisk 模块**，避免与 config / scan / sources
等模块形成循环导入；各异常类仍定义在原模块中。
"""
from __future__ import annotations


class QRiskError(Exception):
    """qrisk 自身错误的基类。不继承 ValueError / RuntimeError。"""


class SDKContractError(QRiskError, ValueError):
    """SDK 契约快照校验失败（签名、公开字段或载荷键集合与冻结清单不一致）。"""
