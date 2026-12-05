"""Coverage contract for the real checkout-to-delivery regression matrix.

Normal dual-mode runs cover every payment-method/route pair, every route in
both MySQLi modes (Wallet), and every method in both modes across the two
sections. Dedicated manual/hosted/ledger/failure suites retain dual-mode
error coverage. A single explicitly requested SQL mode runs every pair for
that mode, permitting the original exhaustive diagnostic without duplication
in routine CI.
"""

METHODS = (
    ("wallet", None), ("bank_transfer", None), ("gift_card", None),
    ("manual_usdt", "BEP20"), ("manual_usdt", "ERC20"),
    ("manual_usdt", "TRC20"), ("manual_trx", "TRON"),
    ("nextpay", None), ("zarinpal", None), ("nowpayments", None),
)
ROUTES = {
    "matrix": ("standard", "renew", "day", "volume"),
    "matrix-buy-variants": ("custom", "agent-single", "agent-bulk"),
}


def methods_for(section, modes, mode):
    if len(modes) == 1:
        return METHODS
    # Keep standard purchase and its subsequent add-ons together. Rotate
    # the non-Wallet method assignment in the independent buy-variant unit.
    offset = int(section == "matrix-buy-variants")
    return tuple(method for index, method in enumerate(METHODS)
                 if index == 0 or modes[(index + offset) % len(modes)] == mode)


def case_names(section, modes):
    return tuple(
        f"{mode}_matrix_{method}{'-' + network.lower() if network else ''}_{route}"
        for mode in modes
        for method, network in methods_for(section, modes, mode)
        for route in ROUTES[section]
    )
