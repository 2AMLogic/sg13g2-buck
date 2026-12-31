# Before and after the keeper

## Start-up hold-off, 135 tuples

Smallest margin of source-referenced gate drive to turn-on threshold before the first PWM command (V). Negative means the switch turned on.

| stage | tuples | failed probes | tuples turned on | worst HS margin | worst LS margin |
|---|---|---|---|---|---|
| without `Rkhq`, matched | 135 | 0 | 24 | -1.3844 (`sf_m40_v315_i0`) | +0.2429 (`tt_p125_v315_i100`) |
| with `Rkhq`, matched | 135 | 0 | 0 | +0.3518 (`ff_p125_v315_i100`) | +0.5145 (`ff_p125_v315_i0`) |
| with `Rkhq`, mismatch seed 1 | 135 | 0 | 0 | +0.3523 (`ff_p125_v315_i0`) | +0.5147 (`ff_p125_v315_i250`) |

### Tuples that turned on without `Rkhq`

| tuple | HS margin before (V) | time (us) | HS margin after (V) |
|---|---|---|---|
| `tt_p125_v315_i0` | -0.9889 | 0.619 | +0.3979 |
| `tt_p125_v315_i100` | -0.9889 | 0.619 | +0.3979 |
| `tt_p125_v315_i250` | -0.9889 | 0.619 | +0.3979 |
| `ff_p125_v315_i0` | -0.8055 | 0.551 | +0.3518 |
| `ff_p125_v315_i100` | -0.8055 | 0.551 | +0.3518 |
| `ff_p125_v315_i250` | -0.8055 | 0.551 | +0.3518 |
| `sf_m40_v315_i0` | -1.3844 | 0.784 | +0.4673 |
| `sf_m40_v315_i100` | -1.3843 | 0.784 | +0.4673 |
| `sf_m40_v315_i250` | -1.3844 | 0.784 | +0.4673 |
| `sf_p27_v300_i0` | -1.1711 | 0.727 | +0.4349 |
| `sf_p27_v300_i100` | -1.1711 | 0.727 | +0.4348 |
| `sf_p27_v300_i250` | -1.1711 | 0.727 | +0.4348 |
| `sf_p27_v315_i0` | -1.2678 | 0.745 | +0.4322 |
| `sf_p27_v315_i100` | -1.2678 | 0.745 | +0.4322 |
| `sf_p27_v315_i250` | -1.2678 | 0.745 | +0.4322 |
| `sf_p125_v270_i0` | -0.7855 | 0.628 | +0.3756 |
| `sf_p125_v270_i100` | -0.7856 | 0.628 | +0.3756 |
| `sf_p125_v270_i250` | -0.7855 | 0.628 | +0.3756 |
| `sf_p125_v300_i0` | -0.9870 | 0.648 | +0.3715 |
| `sf_p125_v300_i100` | -0.9870 | 0.648 | +0.3715 |
| `sf_p125_v300_i250` | -0.9870 | 0.648 | +0.3715 |
| `sf_p125_v315_i0` | -1.0899 | 0.657 | +0.3695 |
| `sf_p125_v315_i100` | -1.0899 | 0.657 | +0.3695 |
| `sf_p125_v315_i250` | -1.0899 | 0.657 | +0.3695 |

## Full-length transients

Before is B's retained result for the tuple, after is the same settings on the stage with `Rkhq`. B did not record hold-off.

### `ss_m40_v315_i0`

| quantity | before | after |
|---|---|---|
| samples | 2.76451e+06 | 2.7646e+06 |
| HS VDS min (V) | -5.44247 | -5.44323 |
| LS VDS (SW-PGND) min (V) | -2.15242 | -2.15252 |
| max abs VGS (V) | 3.02811 | 3.02808 |
| worst charge (pC) | 37.5954 | 37.5953 |
| HS-off gap (ns) | 4.27559 | 4.27742 |
| LS-off gap (ns) | 3.08877 | 3.0895 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.15862 | 3.15863 |
| LS diode peak (mA) | 0.0879964 | 0.0880273 |
| LS diode longest pulse (ns) | 3.42478 | 3.4345 |
| LS diode pulse charge (pC) | 0.12615 | 0.126259 |
| mean VOUT (V) | 1.19675 | 1.19674 |
| pin VIN min (V) | 3.14287 | 3.14286 |
| efficiency (%) | 0.0964669 | 0.0961821 |
| doubling delta (mV) | 0.000525079 | 0.000492245 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.5512 / +0.7072 |
| VGS screen violations | 0 | 0 |

### `tt_p27_v300_i100`

| quantity | before | after |
|---|---|---|
| samples | 3.07643e+06 | 3.07666e+06 |
| HS VDS min (V) | -5.20336 | -5.20339 |
| LS VDS (SW-PGND) min (V) | -2.0686 | -2.06861 |
| max abs VGS (V) | 3.0255 | 3.02547 |
| worst charge (pC) | 49.5496 | 49.5498 |
| HS-off gap (ns) | 4.19173 | 4.19308 |
| LS-off gap (ns) | 2.37689 | 2.37783 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.06332 | 3.06332 |
| LS diode peak (mA) | 0.675927 | 0.675939 |
| LS diode longest pulse (ns) | 3.54069 | 3.54416 |
| LS diode pulse charge (pC) | 0.900869 | 0.901141 |
| mean VOUT (V) | 1.19893 | 1.19892 |
| pin VIN min (V) | 2.93803 | 2.93803 |
| efficiency (%) | 94.0569 | 94.0531 |
| doubling delta (mV) | 0.00171416 | 0.00178826 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.4658 / +0.6276 |
| VGS screen violations | 0 | 0 |

### `ss_p125_v315_i250`

| quantity | before | after |
|---|---|---|
| samples | 3.0879e+06 | 3.08722e+06 |
| HS VDS min (V) | -5.35003 | -5.34995 |
| LS VDS (SW-PGND) min (V) | -2.07596 | -2.07596 |
| max abs VGS (V) | 3.02333 | 3.02324 |
| worst charge (pC) | 65.347 | 65.3556 |
| HS-off gap (ns) | 1.72892 | 1.7316 |
| LS-off gap (ns) | 2.43395 | 2.43603 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.27774 | 3.27775 |
| LS diode peak (mA) | 4.49841 | 4.4978 |
| LS diode longest pulse (ns) | 3.59378 | 3.59212 |
| LS diode pulse charge (pC) | 8.70389 | 8.71122 |
| mean VOUT (V) | 1.19645 | 1.19641 |
| pin VIN min (V) | 3.02041 | 3.02039 |
| efficiency (%) | 87.6991 | 87.6972 |
| doubling delta (mV) | 0.000910989 | 0.000980676 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.4461 / +0.6196 |
| VGS screen violations | 0 | 0 |

### `ss_m40_v315_i100`

| quantity | before | after |
|---|---|---|
| samples | 3.12451e+06 | 3.12434e+06 |
| HS VDS min (V) | -5.44391 | -5.44311 |
| LS VDS (SW-PGND) min (V) | -2.1521 | -2.15165 |
| max abs VGS (V) | 3.02803 | 3.02805 |
| worst charge (pC) | 37.6463 | 37.6447 |
| HS-off gap (ns) | 4.27585 | 4.27742 |
| LS-off gap (ns) | 3.08858 | 3.0893 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.21125 | 3.21127 |
| LS diode peak (mA) | 0.115854 | 0.115911 |
| LS diode longest pulse (ns) | 3.49072 | 3.49791 |
| LS diode pulse charge (pC) | 0.172437 | 0.172609 |
| mean VOUT (V) | 1.19708 | 1.19706 |
| pin VIN min (V) | 3.08699 | 3.08699 |
| efficiency (%) | 94.1958 | 94.1921 |
| doubling delta (mV) | 0.00362082 | 0.00367011 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.5512 / +0.7072 |
| VGS screen violations | 0 | 0 |

### `ff_p125_v315_i250`

| quantity | before | after |
|---|---|---|
| samples | 3.11783e+06 | 3.11679e+06 |
| HS VDS min (V) | -5.1755 | -5.17548 |
| LS VDS (SW-PGND) min (V) | -1.91229 | -1.91227 |
| max abs VGS (V) | 3.02172 | 3.02175 |
| worst charge (pC) | 108.753 | 108.762 |
| HS-off gap (ns) | 2.05171 | 2.05276 |
| LS-off gap (ns) | 1.49966 | 1.50106 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.28837 | 3.28838 |
| LS diode peak (mA) | 3.7894 | 3.79212 |
| LS diode longest pulse (ns) | 83.9197 | 3.74637 |
| LS diode pulse charge (pC) | 7.87999 | 7.88164 |
| mean VOUT (V) | 1.19695 | 1.19693 |
| pin VIN min (V) | 3.01367 | 3.01367 |
| efficiency (%) | 88.9814 | 88.9798 |
| doubling delta (mV) | 6.98121e-05 | 6.66829e-05 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.3518 / +0.5145 |
| VGS screen violations | 0 | 0 |

### `sf_p27_v300_i0`

| quantity | before | after |
|---|---|---|
| samples | 1.89661e+06 | 1.89576e+06 |
| HS VDS min (V) | -5.17003 | -5.16914 |
| LS VDS (SW-PGND) min (V) | -2.03902 | -2.03905 |
| max abs VGS (V) | 3.02575 | 3.02565 |
| worst charge (pC) | 44.9553 | 44.9583 |
| HS-off gap (ns) | 4.21407 | 4.21548 |
| LS-off gap (ns) | 2.319 | 2.3198 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 3.00776 | 3.00776 |
| LS diode peak (mA) | 0.58549 | 0.587685 |
| LS diode longest pulse (ns) | 85.0316 | 3.45766 |
| LS diode pulse charge (pC) | 0.710143 | 0.712935 |
| mean VOUT (V) | 1.19682 | 1.19681 |
| pin VIN min (V) | 2.99561 | 2.99561 |
| efficiency (%) | 0.0921142 | 0.0918461 |
| doubling delta (mV) | 0.00164933 | 0.00171636 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.4349 / +0.6533 |
| VGS screen violations | 0 | 0 |

### `ss_m40_v270_i250`

| quantity | before | after |
|---|---|---|
| samples | 3.24744e+06 | 3.24744e+06 |
| HS VDS min (V) | -5.14858 | -5.14862 |
| LS VDS (SW-PGND) min (V) | -2.29087 | -2.29082 |
| max abs VGS (V) | 2.99699 | 2.99699 |
| worst charge (pC) | 31.3633 | 31.3644 |
| HS-off gap (ns) | 3.83475 | 3.83636 |
| LS-off gap (ns) | 4.71212 | 4.71275 |
| overlap (ps) | 0 | 0 |
| pin VIN max (V) | 2.80958 | 2.80958 |
| LS diode peak (mA) | 0.370059 | 0.370144 |
| LS diode longest pulse (ns) | 4.26105 | 4.27041 |
| LS diode pulse charge (pC) | 0.685664 | 0.686233 |
| mean VOUT (V) | 1.19692 | 1.1969 |
| pin VIN min (V) | 2.57802 | 2.57803 |
| efficiency (%) | 89.9542 | 89.9525 |
| doubling delta (mV) | 0.00217794 | 0.00214886 |
| total overlap (ps) | 0 | 0 |
| HS / LS hold-off margin (V) | not recorded | +0.5609 / +0.7074 |
| VGS screen violations | 0 | 0 |

