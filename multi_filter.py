# -*- coding: utf-8 -*-
"""多仓入口（只有 urls、没有资源）不参与合并。"""


def filter_multi(config):
    if not isinstance(config, dict):
        raise ValueError("JSON 根节点必须是对象")
    if isinstance(config.get("urls"), list) and not config.get("sites") and not config.get("lives"):
        return None
    return config
