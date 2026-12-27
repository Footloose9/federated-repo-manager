"""Verifier-pinned policy ratchet floor.

These constants are part of the verifier, not of any root-signed registry.
A compromised or coerced quorum of root signers can therefore publish a newer
registry, but cannot make a conforming verifier accept disabled hardware
enforcement or a lower registry epoch than the floor compiled here.
"""

SCHEMA = "mw/verifier-ratchet/v1"
MINIMUM_EPOCH = 1
# Two hardware domains are accepted only together with the neutral witness
# (the Pi-5). quorum.py enforces that: fewer than 3 hardware domains requires
# vertex "pi5" among them, so the owner phone is optional for a routine round
# but the neutral witness is mandatory. See PHONE_WITNESS_APP_V55_DESIGN_20261226.md.
MINIMUM_HW_DOMAINS = 2
NEUTRAL_VERTEX = "pi5"
REQUIRE_HW_ENDORSEMENT = True

# Tier floors (P1). A tiered registry declares:
#   tier1_*  : routine refresh limits (laptop + pi5, phone optional)
#   tier2_require_phone : protected effects require the owner phone
MINIMUM_TIER1_DOMAINS = 2
MINIMUM_TIER1_HW_DOMAINS = 1
# Compiled floor is "not yet raised"; protected-effect verification raises it
# to True by override.  A verifier that raised the floor can never lower it.
REQUIRE_PHONE_FOR_TIER2 = None

_INT_FLOORS = ("minimum_epoch", "minimum_hw_domains",
               "minimum_tier1_domains", "minimum_tier1_hw_domains")
_BOOL_FLOORS = ("require_hw_endorsement", "require_phone_for_tier2")


def floors():
    return {
        "minimum_epoch": MINIMUM_EPOCH,
        "minimum_hw_domains": MINIMUM_HW_DOMAINS,
        "require_hw_endorsement": REQUIRE_HW_ENDORSEMENT,
        "minimum_tier1_domains": MINIMUM_TIER1_DOMAINS,
        "minimum_tier1_hw_domains": MINIMUM_TIER1_HW_DOMAINS,
        "require_phone_for_tier2": REQUIRE_PHONE_FOR_TIER2,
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
        if key in _INT_FLOORS and kwargs[key] is not None and value < kwargs[key]:
            raise _registry.RegistryInvalid("policy_ratchet_floor_lowered")
        if key in _BOOL_FLOORS and kwargs[key] and not value:
            raise _registry.RegistryInvalid("policy_ratchet_floor_lowered")
        kwargs[key] = value
    return _registry.parse_registry(reg, root_pub_raw, root_anchor=root_anchor, **kwargs)
