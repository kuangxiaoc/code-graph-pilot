from worse.leaves import (
    leaf_a,
    leaf_b,
    leaf_c,
    leaf_d,
    leaf_e,
    leaf_f,
    leaf_g,
    leaf_h,
)


def hub() -> str:
    leaf_a()
    leaf_b()
    leaf_c()
    leaf_d()
    leaf_e()
    leaf_f()
    leaf_g()
    return leaf_h()
