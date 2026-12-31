v {xschem version=3.4.7 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
C {sg13g2_pr/sg13_hv_pmos.sym} 0 0 0 0 {name=HS
w=24000u
l=0.5u
ng=2400
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 30 0 0 {name=l1 lab=sw}
C {devices/lab_pin.sym} -20 0 0 0 {name=l2 lab=ghs}
C {devices/lab_pin.sym} 20 -30 0 0 {name=l3 lab=vin}
C {devices/lab_pin.sym} 20 0 0 0 {name=l4 lab=vin}
C {sg13g2_pr/sg13_hv_nmos.sym} 300 0 0 0 {name=LS
w=12000u
l=0.6u
ng=1200
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 -30 0 0 {name=l5 lab=sw}
C {devices/lab_pin.sym} 280 0 0 0 {name=l6 lab=gls}
C {devices/lab_pin.sym} 320 30 0 0 {name=l7 lab=pgnd}
C {devices/lab_pin.sym} 320 0 0 0 {name=l8 lab=pgnd}
C {devices/res.sym} 600 0 0 0 {name=Rsghs value=10 m=1}
C {devices/lab_pin.sym} 600 -30 0 0 {name=l9 lab=ghd}
C {devices/lab_pin.sym} 600 30 0 0 {name=l10 lab=ghs}
C {devices/res.sym} 900 0 0 0 {name=Rsgls value=20 m=1}
C {devices/lab_pin.sym} 900 -30 0 0 {name=l11 lab=gld}
C {devices/lab_pin.sym} 900 30 0 0 {name=l12 lab=gls}
C {devices/res.sym} 1200 0 0 0 {name=Rghs value=100k m=1}
C {devices/lab_pin.sym} 1200 -30 0 0 {name=l13 lab=ghs}
C {devices/lab_pin.sym} 1200 30 0 0 {name=l14 lab=vin}
C {devices/res.sym} 1500 0 0 0 {name=Rgls value=100k m=1}
C {devices/lab_pin.sym} 1500 -30 0 0 {name=l15 lab=gls}
C {devices/lab_pin.sym} 1500 30 0 0 {name=l16 lab=pgnd}
C {sg13g2_pr/sg13_lv_pmos.sym} 0 160 0 0 {name=HAP
w=8u
l=0.13u
ng=2
m=1
model=sg13_lv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 190 0 0 {name=l17 lab=hn}
C {devices/lab_pin.sym} -20 160 0 0 {name=l18 lab=hscmd}
C {devices/lab_pin.sym} 20 130 0 0 {name=l19 lab=vdd12}
C {devices/lab_pin.sym} 20 160 0 0 {name=l20 lab=vdd12}
C {sg13g2_pr/sg13_lv_nmos.sym} 300 160 0 0 {name=HAN
w=4u
l=0.13u
ng=1
m=1
model=sg13_lv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 130 0 0 {name=l21 lab=hn}
C {devices/lab_pin.sym} 280 160 0 0 {name=l22 lab=hscmd}
C {devices/lab_pin.sym} 320 190 0 0 {name=l23 lab=pgnd}
C {devices/lab_pin.sym} 320 160 0 0 {name=l24 lab=pgnd}
C {sg13g2_pr/sg13_lv_pmos.sym} 600 160 0 0 {name=HBP
w=8u
l=0.13u
ng=2
m=1
model=sg13_lv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 190 0 0 {name=l25 lab=hp}
C {devices/lab_pin.sym} 580 160 0 0 {name=l26 lab=hn}
C {devices/lab_pin.sym} 620 130 0 0 {name=l27 lab=vdd12}
C {devices/lab_pin.sym} 620 160 0 0 {name=l28 lab=vdd12}
C {sg13g2_pr/sg13_lv_nmos.sym} 900 160 0 0 {name=HBN
w=4u
l=0.13u
ng=1
m=1
model=sg13_lv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 130 0 0 {name=l29 lab=hp}
C {devices/lab_pin.sym} 880 160 0 0 {name=l30 lab=hn}
C {devices/lab_pin.sym} 920 190 0 0 {name=l31 lab=pgnd}
C {devices/lab_pin.sym} 920 160 0 0 {name=l32 lab=pgnd}
C {sg13g2_pr/sg13_lv_pmos.sym} 1200 160 0 0 {name=LAP
w=8u
l=0.13u
ng=2
m=1
model=sg13_lv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 190 0 0 {name=l33 lab=ln}
C {devices/lab_pin.sym} 1180 160 0 0 {name=l34 lab=lscmd}
C {devices/lab_pin.sym} 1220 130 0 0 {name=l35 lab=vdd12}
C {devices/lab_pin.sym} 1220 160 0 0 {name=l36 lab=vdd12}
C {sg13g2_pr/sg13_lv_nmos.sym} 1500 160 0 0 {name=LAN
w=4u
l=0.13u
ng=1
m=1
model=sg13_lv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 130 0 0 {name=l37 lab=ln}
C {devices/lab_pin.sym} 1480 160 0 0 {name=l38 lab=lscmd}
C {devices/lab_pin.sym} 1520 190 0 0 {name=l39 lab=pgnd}
C {devices/lab_pin.sym} 1520 160 0 0 {name=l40 lab=pgnd}
C {sg13g2_pr/sg13_lv_pmos.sym} 0 320 0 0 {name=LBP
w=8u
l=0.13u
ng=2
m=1
model=sg13_lv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 350 0 0 {name=l41 lab=lp}
C {devices/lab_pin.sym} -20 320 0 0 {name=l42 lab=ln}
C {devices/lab_pin.sym} 20 290 0 0 {name=l43 lab=vdd12}
C {devices/lab_pin.sym} 20 320 0 0 {name=l44 lab=vdd12}
C {sg13g2_pr/sg13_lv_nmos.sym} 300 320 0 0 {name=LBN
w=4u
l=0.13u
ng=1
m=1
model=sg13_lv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 290 0 0 {name=l45 lab=lp}
C {devices/lab_pin.sym} 280 320 0 0 {name=l46 lab=ln}
C {devices/lab_pin.sym} 320 350 0 0 {name=l47 lab=pgnd}
C {devices/lab_pin.sym} 320 320 0 0 {name=l48 lab=pgnd}
C {sg13g2_pr/sg13_hv_nmos.sym} 600 320 0 0 {name=HN1
w=40u
l=0.6u
ng=8
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 290 0 0 {name=l49 lab=hqb}
C {devices/lab_pin.sym} 580 320 0 0 {name=l50 lab=hp}
C {devices/lab_pin.sym} 620 350 0 0 {name=l51 lab=pgnd}
C {devices/lab_pin.sym} 620 320 0 0 {name=l52 lab=pgnd}
C {sg13g2_pr/sg13_hv_nmos.sym} 900 320 0 0 {name=HN2
w=40u
l=0.6u
ng=8
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 290 0 0 {name=l53 lab=hq}
C {devices/lab_pin.sym} 880 320 0 0 {name=l54 lab=hn}
C {devices/lab_pin.sym} 920 350 0 0 {name=l55 lab=pgnd}
C {devices/lab_pin.sym} 920 320 0 0 {name=l56 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 1200 320 0 0 {name=HP1
w=3u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 350 0 0 {name=l57 lab=hqb}
C {devices/lab_pin.sym} 1180 320 0 0 {name=l58 lab=hq}
C {devices/lab_pin.sym} 1220 290 0 0 {name=l59 lab=vdrv}
C {devices/lab_pin.sym} 1220 320 0 0 {name=l60 lab=vdrv}
C {sg13g2_pr/sg13_hv_pmos.sym} 1500 320 0 0 {name=HP2
w=3u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 350 0 0 {name=l61 lab=hq}
C {devices/lab_pin.sym} 1480 320 0 0 {name=l62 lab=hqb}
C {devices/lab_pin.sym} 1520 290 0 0 {name=l63 lab=vdrv}
C {devices/lab_pin.sym} 1520 320 0 0 {name=l64 lab=vdrv}
C {devices/res.sym} 0 480 0 0 {name=Rkhq value=500k m=1}
C {devices/lab_pin.sym} 0 450 0 0 {name=l65 lab=hq}
C {devices/lab_pin.sym} 0 510 0 0 {name=l66 lab=pgnd}
C {sg13g2_pr/sg13_hv_nmos.sym} 300 480 0 0 {name=UN1
w=20u
l=0.6u
ng=4
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 450 0 0 {name=l67 lab=c1}
C {devices/lab_pin.sym} 280 480 0 0 {name=l68 lab=hq}
C {devices/lab_pin.sym} 320 510 0 0 {name=l69 lab=pgnd}
C {devices/lab_pin.sym} 320 480 0 0 {name=l70 lab=pgnd}
C {sg13g2_pr/sg13_hv_nmos.sym} 600 480 0 0 {name=UN2
w=20u
l=0.6u
ng=4
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 450 0 0 {name=l71 lab=c2}
C {devices/lab_pin.sym} 580 480 0 0 {name=l72 lab=hqb}
C {devices/lab_pin.sym} 620 510 0 0 {name=l73 lab=pgnd}
C {devices/lab_pin.sym} 620 480 0 0 {name=l74 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 900 480 0 0 {name=UC1
w=30u
l=0.5u
ng=6
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 510 0 0 {name=l75 lab=c1}
C {devices/lab_pin.sym} 880 480 0 0 {name=l76 lab=vcas}
C {devices/lab_pin.sym} 920 450 0 0 {name=l77 lab=m1}
C {devices/lab_pin.sym} 920 480 0 0 {name=l78 lab=vin}
C {sg13g2_pr/sg13_hv_pmos.sym} 1200 480 0 0 {name=UC2
w=30u
l=0.5u
ng=6
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 510 0 0 {name=l79 lab=c2}
C {devices/lab_pin.sym} 1180 480 0 0 {name=l80 lab=vcas}
C {devices/lab_pin.sym} 1220 450 0 0 {name=l81 lab=m2}
C {devices/lab_pin.sym} 1220 480 0 0 {name=l82 lab=vin}
C {sg13g2_pr/sg13_hv_pmos.sym} 1500 480 0 0 {name=UP1
w=5u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 510 0 0 {name=l83 lab=m1}
C {devices/lab_pin.sym} 1480 480 0 0 {name=l84 lab=m2}
C {devices/lab_pin.sym} 1520 450 0 0 {name=l85 lab=vin}
C {devices/lab_pin.sym} 1520 480 0 0 {name=l86 lab=vin}
C {sg13g2_pr/sg13_hv_pmos.sym} 0 640 0 0 {name=UP2
w=5u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 670 0 0 {name=l87 lab=m2}
C {devices/lab_pin.sym} -20 640 0 0 {name=l88 lab=m1}
C {devices/lab_pin.sym} 20 610 0 0 {name=l89 lab=vin}
C {devices/lab_pin.sym} 20 640 0 0 {name=l90 lab=vin}
C {devices/res.sym} 300 640 0 0 {name=Rkhs value=500k m=1}
C {devices/lab_pin.sym} 300 610 0 0 {name=l91 lab=m1}
C {devices/lab_pin.sym} 300 670 0 0 {name=l92 lab=vin}
C {sg13g2_pr/sg13_hv_pmos.sym} 600 640 0 0 {name=H1P
w=15u
l=0.5u
ng=3
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 670 0 0 {name=l93 lab=h1}
C {devices/lab_pin.sym} 580 640 0 0 {name=l94 lab=m1}
C {devices/lab_pin.sym} 620 610 0 0 {name=l95 lab=vin}
C {devices/lab_pin.sym} 620 640 0 0 {name=l96 lab=vin}
C {sg13g2_pr/sg13_hv_nmos.sym} 900 640 0 0 {name=H1N
w=5u
l=0.6u
ng=1
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 610 0 0 {name=l97 lab=h1}
C {devices/lab_pin.sym} 880 640 0 0 {name=l98 lab=m1}
C {devices/lab_pin.sym} 920 670 0 0 {name=l99 lab=vneg}
C {devices/lab_pin.sym} 920 640 0 0 {name=l100 lab=vneg}
C {sg13g2_pr/sg13_hv_pmos.sym} 1200 640 0 0 {name=H2P
w=72u
l=0.5u
ng=12
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 670 0 0 {name=l101 lab=h2}
C {devices/lab_pin.sym} 1180 640 0 0 {name=l102 lab=h1}
C {devices/lab_pin.sym} 1220 610 0 0 {name=l103 lab=vin}
C {devices/lab_pin.sym} 1220 640 0 0 {name=l104 lab=vin}
C {sg13g2_pr/sg13_hv_nmos.sym} 1500 640 0 0 {name=H2N
w=24u
l=0.6u
ng=4
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 610 0 0 {name=l105 lab=h2}
C {devices/lab_pin.sym} 1480 640 0 0 {name=l106 lab=h1}
C {devices/lab_pin.sym} 1520 670 0 0 {name=l107 lab=vneg}
C {devices/lab_pin.sym} 1520 640 0 0 {name=l108 lab=vneg}
C {sg13g2_pr/sg13_hv_pmos.sym} 0 800 0 0 {name=H3P
w=360u
l=0.5u
ng=60
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 830 0 0 {name=l109 lab=h3}
C {devices/lab_pin.sym} -20 800 0 0 {name=l110 lab=h2}
C {devices/lab_pin.sym} 20 770 0 0 {name=l111 lab=vin}
C {devices/lab_pin.sym} 20 800 0 0 {name=l112 lab=vin}
C {sg13g2_pr/sg13_hv_nmos.sym} 300 800 0 0 {name=H3N
w=120u
l=0.6u
ng=20
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 770 0 0 {name=l113 lab=h3}
C {devices/lab_pin.sym} 280 800 0 0 {name=l114 lab=h2}
C {devices/lab_pin.sym} 320 830 0 0 {name=l115 lab=vneg}
C {devices/lab_pin.sym} 320 800 0 0 {name=l116 lab=vneg}
C {sg13g2_pr/sg13_hv_pmos.sym} 600 800 0 0 {name=H4P
w=1800u
l=0.5u
ng=200
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 830 0 0 {name=l117 lab=ghd}
C {devices/lab_pin.sym} 580 800 0 0 {name=l118 lab=h3}
C {devices/lab_pin.sym} 620 770 0 0 {name=l119 lab=vin}
C {devices/lab_pin.sym} 620 800 0 0 {name=l120 lab=vin}
C {sg13g2_pr/sg13_hv_nmos.sym} 900 800 0 0 {name=H4N
w=600u
l=0.6u
ng=100
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 770 0 0 {name=l121 lab=ghd}
C {devices/lab_pin.sym} 880 800 0 0 {name=l122 lab=h3}
C {devices/lab_pin.sym} 920 830 0 0 {name=l123 lab=vneg}
C {devices/lab_pin.sym} 920 800 0 0 {name=l124 lab=vneg}
C {sg13g2_pr/sg13_hv_nmos.sym} 1200 800 0 0 {name=LN1
w=40u
l=0.6u
ng=8
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 770 0 0 {name=l125 lab=lqb}
C {devices/lab_pin.sym} 1180 800 0 0 {name=l126 lab=lp}
C {devices/lab_pin.sym} 1220 830 0 0 {name=l127 lab=pgnd}
C {devices/lab_pin.sym} 1220 800 0 0 {name=l128 lab=pgnd}
C {sg13g2_pr/sg13_hv_nmos.sym} 1500 800 0 0 {name=LN2
w=40u
l=0.6u
ng=8
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 770 0 0 {name=l129 lab=lq}
C {devices/lab_pin.sym} 1480 800 0 0 {name=l130 lab=ln}
C {devices/lab_pin.sym} 1520 830 0 0 {name=l131 lab=pgnd}
C {devices/lab_pin.sym} 1520 800 0 0 {name=l132 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 0 960 0 0 {name=LP1
w=3u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 990 0 0 {name=l133 lab=lqb}
C {devices/lab_pin.sym} -20 960 0 0 {name=l134 lab=lq}
C {devices/lab_pin.sym} 20 930 0 0 {name=l135 lab=vdrv}
C {devices/lab_pin.sym} 20 960 0 0 {name=l136 lab=vdrv}
C {sg13g2_pr/sg13_hv_pmos.sym} 300 960 0 0 {name=LP2
w=3u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 990 0 0 {name=l137 lab=lq}
C {devices/lab_pin.sym} 280 960 0 0 {name=l138 lab=lqb}
C {devices/lab_pin.sym} 320 930 0 0 {name=l139 lab=vdrv}
C {devices/lab_pin.sym} 320 960 0 0 {name=l140 lab=vdrv}
C {devices/res.sym} 600 960 0 0 {name=Rkls value=500k m=1}
C {devices/lab_pin.sym} 600 930 0 0 {name=l141 lab=lq}
C {devices/lab_pin.sym} 600 990 0 0 {name=l142 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 900 960 0 0 {name=L1P
w=9u
l=0.5u
ng=1
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 990 0 0 {name=l143 lab=l1}
C {devices/lab_pin.sym} 880 960 0 0 {name=l144 lab=lq}
C {devices/lab_pin.sym} 920 930 0 0 {name=l145 lab=vdrv}
C {devices/lab_pin.sym} 920 960 0 0 {name=l146 lab=vdrv}
C {sg13g2_pr/sg13_hv_nmos.sym} 1200 960 0 0 {name=L1N
w=3u
l=0.6u
ng=1
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 930 0 0 {name=l147 lab=l1}
C {devices/lab_pin.sym} 1180 960 0 0 {name=l148 lab=lq}
C {devices/lab_pin.sym} 1220 990 0 0 {name=l149 lab=pgnd}
C {devices/lab_pin.sym} 1220 960 0 0 {name=l150 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 1500 960 0 0 {name=L2P
w=36u
l=0.5u
ng=6
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1520 990 0 0 {name=l151 lab=l2}
C {devices/lab_pin.sym} 1480 960 0 0 {name=l152 lab=l1}
C {devices/lab_pin.sym} 1520 930 0 0 {name=l153 lab=vdrv}
C {devices/lab_pin.sym} 1520 960 0 0 {name=l154 lab=vdrv}
C {sg13g2_pr/sg13_hv_nmos.sym} 0 1120 0 0 {name=L2N
w=12u
l=0.6u
ng=2
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 20 1090 0 0 {name=l155 lab=l2}
C {devices/lab_pin.sym} -20 1120 0 0 {name=l156 lab=l1}
C {devices/lab_pin.sym} 20 1150 0 0 {name=l157 lab=pgnd}
C {devices/lab_pin.sym} 20 1120 0 0 {name=l158 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 300 1120 0 0 {name=L3P
w=144u
l=0.5u
ng=24
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 320 1150 0 0 {name=l159 lab=l3}
C {devices/lab_pin.sym} 280 1120 0 0 {name=l160 lab=l2}
C {devices/lab_pin.sym} 320 1090 0 0 {name=l161 lab=vdrv}
C {devices/lab_pin.sym} 320 1120 0 0 {name=l162 lab=vdrv}
C {sg13g2_pr/sg13_hv_nmos.sym} 600 1120 0 0 {name=L3N
w=48u
l=0.6u
ng=8
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 620 1090 0 0 {name=l163 lab=l3}
C {devices/lab_pin.sym} 580 1120 0 0 {name=l164 lab=l2}
C {devices/lab_pin.sym} 620 1150 0 0 {name=l165 lab=pgnd}
C {devices/lab_pin.sym} 620 1120 0 0 {name=l166 lab=pgnd}
C {sg13g2_pr/sg13_hv_pmos.sym} 900 1120 0 0 {name=L4P
w=720u
l=0.5u
ng=100
m=1
model=sg13_hv_pmos
spiceprefix=X
}
C {devices/lab_pin.sym} 920 1150 0 0 {name=l167 lab=gld}
C {devices/lab_pin.sym} 880 1120 0 0 {name=l168 lab=l3}
C {devices/lab_pin.sym} 920 1090 0 0 {name=l169 lab=vdrv}
C {devices/lab_pin.sym} 920 1120 0 0 {name=l170 lab=vdrv}
C {sg13g2_pr/sg13_hv_nmos.sym} 1200 1120 0 0 {name=L4N
w=240u
l=0.6u
ng=40
m=1
model=sg13_hv_nmos
spiceprefix=X
}
C {devices/lab_pin.sym} 1220 1090 0 0 {name=l171 lab=gld}
C {devices/lab_pin.sym} 1180 1120 0 0 {name=l172 lab=l3}
C {devices/lab_pin.sym} 1220 1150 0 0 {name=l173 lab=pgnd}
C {devices/lab_pin.sym} 1220 1120 0 0 {name=l174 lab=pgnd}
C {devices/iopin.sym} -200 0 0 0 {name=l175 lab=vin}
C {devices/iopin.sym} -200 60 0 0 {name=l176 lab=pgnd}
C {devices/iopin.sym} -200 120 0 0 {name=l177 lab=sw}
C {devices/iopin.sym} -200 180 0 0 {name=l178 lab=vdd12}
C {devices/iopin.sym} -200 240 0 0 {name=l179 lab=vdrv}
C {devices/iopin.sym} -200 300 0 0 {name=l180 lab=vneg}
C {devices/iopin.sym} -200 360 0 0 {name=l181 lab=vcas}
C {devices/iopin.sym} -200 420 0 0 {name=l182 lab=hscmd}
C {devices/iopin.sym} -200 480 0 0 {name=l183 lab=lscmd}
