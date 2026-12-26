"""Verifier-pinned policy ratchet floor.

These constants are part of the verifier, not of any root-signed registry.
A compromised or coerced quorum of root signers can therefore publish a newer
registry, but cannot make a conforming verifier accept disabled hardware
enforcement or a lower registry epoch than the floor compiled here.
"""

SCHEMA = "mw/verifier-ratchet/v1"
MINIMUM_EPOCH = 0
MINIMUM_HW_DOMAINS = 2
REQUIRE_HW_ENDORSEMENT = True


def floors():
    return {
        "minimum_epoch": MINIMUM_EPOCH,
        "minimum_hw_domains": MINIMUM_HW_DOMAINS,
        "require_hw_endorsement": REQUIRE_HW_ENDORSEMENT,
    }


def parse_registry(reg, root_pub_raw=None, *, root_anchor=None, **overrides):
    """Parse a registry with at least the compiled-in verifier floors.

    Callers may raise a floor for a particular operation by passing an override,
    but cannot lower the compiled-in floor.
    """
    from . import registry as _registry
    kwargs = floors()
    for key, value in overrides.items():
        if key not in kwargs:
            raise TypeError("unknown floor override: %s" % key)
        if key == "minimum_epoch" and value < kwargs[key]:
            raise _registry.RegistryInvalid("policy_ratchet_floor_lowered")
        if key == "minimum_hw_domains" and value < kwargs[key]:
            raise _registry.RegistryInvalid("policy_ratchet_floor_lowered")
        if key == "require_hw_endorsement" and kwargs[key] and not value:
            raise _registry.RegistryInvalid("policy_ratchet_floor_lowered")
        kwargs[key] = value
    return _registry.parse_registry(reg, root_pub_raw, root_anchor=root_anchor, **kwargs)
