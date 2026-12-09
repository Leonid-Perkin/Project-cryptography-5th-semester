"""ЛР8. Реализуйте функции по требованиям TASK.md."""
from .parameters import require_int, validate_group, validate_modulus
from .primitives import mod_pow


def dh_public(p, g, private):
    validate_group(p, g)
    require_int(private, 2, p - 2)
    return mod_pow(g, private, p)


def dh_shared(p, private, peer_public):
    validate_modulus(p)
    require_int(private, 2, p - 2)
    require_int(peer_public, 2, p - 1)
    return mod_pow(peer_public, private, p)
