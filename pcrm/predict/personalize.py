"""U-05 개인화 유예 배수 (FR-24).

자주 금방 돌아오는 대상은 정리하기 전에 더 오래 기다린다. 최근 14일 동안 그 대상에 대한
제한 조치 n건 중 30초 안에 돌아온 건수 e로 r = (e+1)/(n+10)을 구하고, g = clamp(1+2r, 1, 2).
분모의 +10은 조치가 몇 건 안 될 때 배수가 급하게 바뀌지 않게 한다.
"""
from __future__ import annotations


def grace_factor(n_actions: int, n_early_returns: int) -> float:
    r = (n_early_returns + 1) / (n_actions + 10)
    return round(min(2.0, max(1.0, 1 + 2 * r)), 3)
