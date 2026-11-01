"""Finite original H9 MR1/NONE contracts; no engine, orders or remote calls.

Synthetic worker receipts exercise the real parser/package path. The compressed
public fixture separately preserves actual 10050/10051 results, frozen plans,
the original signed BO1 archive/receipt and one confirmed N16 light result.
It contains no key, market rows or private configuration.
"""
import ast
import base64
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO/'tests'), str(REPO/'core/producer'), str(REPO/'producer'),
               str(REPO/'core/runner'), str(REPO)]
import analysis_gate_v1 as Gate
import historical_research_v1 as History
import loop as Loop
import node_runtime_v1 as Node
import pack_new as Pack
import refresh_hub_status as Refresh
import research_item as Core
import result_delivery as Delivery
import supply_core as S
from producer import runtime_context_v1 as R
import test_r55_native_h9_node_analysis as Existing
import test_r55_native_h9_diagnostic_config as Diagnostic
import test_r55_native_h9_packaging as Packaging

POLICY = Gate.NATIVE_H9_DIAGNOSTIC_POLICY
MARKERS = {'native_h9_arm':'mean_reversion_none', 'param_id':'MR1',
           'strategy_class':'QFThinMR1', 'analysis_config_policy':POLICY}
PUBLIC_ORIGINALS_B85 = (
    'c-ri}+mc&HmL>QrVKkeOWTpW9eqnW%btD-~g%w4zNJ=%8r8Kl(87M^nkpO}cQzo;q{(*j($9b5Sd6*xVo)4O~p3j)I&jAns0ucZ*'
    '5Ft_xl`2I72Y&preeboFyKn#HQ5y7XZ+KpE_adYp!~62+$uEz>FrD^3l<w#>2yGrcc@&K>IlCkS*H(I!ESF3&tBPPj3g(pYrb?^1'
    '@>b<wO5{OiQ$p}I2><BoM`1iJ=NIE{FQYt{jblMGAB-&0c`ITvRhTFw4?cOFGRiA4ac@{H*87-Hhoo7lHTZZ{-ssU2{`I3YEMbf`'
    'gfR*iOqfH?4;g>Q)Dy0r2-o3S2&Vsx-}Ue_Jj5B(9Dn_>*QW}-JbHKX{c-mj-+lhwix=H@$8X<tUmrdFr=vd|<Dv7=@6|FIUv)^b'
    'RjX2EL@lf0$rfiAcT(6GJ(JQi$BZaeaJ0&6C#{nzc^8=C3avt+{V=9Jo(ur~GU%h=S8q=Kbn^1(Mfd2<({HFsuV1}=clGqC?+(l8'
    '@@%duE`^v<RK-~pxHKZ@oU*INJG_VsWokuLP(_g<H!K9<iYlsVt3&l-q3{o7IBF{rMU_&?;Fxtq6fab*PBLbU(YDqsYZOdkI8w=Y'
    'apob_;Br+#gb<v)Dt2O6-O(6hgp!}Wdinh1&9}$Tt{xece(v`A<I*3m8bc*9j2&h?6N<*LUw)?NT7xPVgLL}n3H$od^hJ${p_>ZX'
    'F^V{(F>eO^@Q<(f;ZW;S|A7YoA`HWM`#8R!4~Bz$nac255%_LcQt4fcX?~>Bl71XDe;Q=GZ!|cYj^E2y@47Eu9X)GW*Np9ZeERz6'
    '?OXi4_Ri4DVRTwXS0Cb?wKop2ch(z!?1q%e1x)$TlN!!O<?Ba(y$ol)+Dp?HeE0I7UcUO5m-ykR_a5DMIV{t%e*OAUzPvc2XUpvO'
    '_hP%4Zlk6);iu3W_xkTAeSj&LhaZQR{j2_JyK*u#hdX#Tnb9Tn-}lFFPM)8jqkp}6*|1c6Gq@bb!OxGU_AvQ!^w?PK6IY7Eq79sl'
    'a+SyGb7e-$iiuH5fn$QZaWP0OqAw|HmQh!sFl##hPOZLr+pJ6PTJW^Y5379`*}v`>DU@vNe*^<O4_A|wuj-YrAN{R&fe#-4wLZp('
    'jC<#0+9RXKYiCD?e*9}|vW=zJVJUwrkFQ)suYYlgKE11-c>L|r%aiBuw{7R*O=HY%)ccno9-a0^<H7J_H-~ZPMtEvi+7Ec-he!3Y'
    '`Ac^Qn`=KwXM<76`15#pS-!^K2j>@OrTKR9Neyw>%nf>~ogF_sBBwL_5Y8rJiEn;*q!{dzv7D<hQd*`XW5raB0OW+!Dh3@R&qXW2'
    'xMfK@%a|(&S4`nU_QN9-JPbc|2eppMxO*Oc?w*f+ARo2(d9T0n^Zua!w=x`bhl8KyzoikxFrQzHy61xopRmx7$-{`m_{;3k?!^H9'
    ';A7LQH%I@{{q}8_8~o4P<9F{~9DjTK@?H1si&yV{z)(}Ck~bOczCVjHQfUNmZLC#3vOw|38iz<FRYjnRIu*f<HkET;N@mV;ohkYU'
    'C4bBQG^piG9eVt~96f#4{qEh<?w{VAJZt-K+WzJN%wo;p-wtUyGa+2llJhY9ap!&PGLKFNEqsV31X*Hr-bA=pr>uqbDg&!##Vg58'
    'QGsczw9s&=-U;W}=hVj+p*L*5eD}@c@7_Lp_k{kZX~D&?oB|4VPY0JnDq1KuDY+ulm*!XebTU*Ka04;79gENpXCFtsQ47f4&)4Dk'
    'JI=b#PLBTc5?JiyY4_!;?$P&0Cohiv_~N+x^yu};JK(kNc~gNHP{w3*+kzG*LeSh<xJ2fq_fq7D2&Y73+;9$ax02h8S>cp&u$+Kl'
    'QZ|=Zc$6mDc91UNk>^Vd8dFQ-5t>T|VMs(-EH^%TrhNc*hO;t3kySVgSCvYF7ppwsO-9<bH^|4f^+vCDsY9FpIpn8@^Uk*M((QBc'
    '<G67af@{N3!d#Vf@VYWI#sJTAAksuFssdrYR;dva5gBrhu>{n$Mx_#JoGY4A0r6v7r4<!v9Mp<BNB~_a7b{_HmVmzq#5}m-@pdJ%'
    'w3(~wlJ_Af4KQ4i!?aM$V>U>eB=H#mXq@d0m7wXnq6P{v&+5e*2mxPaFq{|&yamnG0c1zhOwEXvt|SBMQ?ubQP&71Jpn5E74+s=7'
    '9=}e9rhDD7fYK~FmR!;q5G?`4dHc|a&P*n&Eq5Ub(72pbP*ExaO2B*s?4mKOPM8!^#wRdQkUNtMm$kLJ(tqFUm+8w*hqJklyEBlP'
    'dq5ZC=CQU0PdI>GFp={BURb~#m69+D^s<UvdQcT3bv1z_jG9ycj8Y1T11hPK6HCo&8m!S>gk8-`5Gg#f3~;L!rVyUNYK-?56-P@k'
    'xLipATh9vf0}mLk5yo{*N@ZDi+qNrA6Ncwau@M0GN1#Y@Yo&E8xA>e1i)g+Egu2BMHCX?w?Z!7+cduwCnOVa+Cw^o!rrGxXV;4g@'
    '8Z|%o=jZQEd;RGPuKTpfhr`f+Uv3INzb-WQ;w((9cph9`cU)TP2zO$uVhlLkI_8sLCY$UrXOh53O2eGyK9-_V;?lyX!S4&=I=oJ6'
    'E3n?nYt|W+2P*W6H4dvvmwiO>MOv<47nqxs$gN6fgR1aeup~fi=8a&bI6h||6Fl4&dq-HhWEi_GnnodB=J#bhi9PS%56gRucQ;*J'
    'cH3{d=`;+Rfke-e?OZ+dQ#eEHFBqoWn3iq6r-+U4`M&W+o{SAVw)tQ(swn#EN2>YFQb}k8Rc!>DO+=gO1Z)q^GQ~xZ2z)?3?tO0z'
    'T0cH*`Xdd7g&0P^3}?KeOQfQ6@v*h#tI_rVcs7{KSwIlX0Mc5joZ%mg2#R6uMqZ3%-W9+W6@_*+YM4aKg{3Md9uXA=>%63(L^eE~'
    'e8!*{_!78#xUYmDRCKQJdho!;r3xb|h^8QBwnWbv_sR%wO9co*T(EOq6hthRik5ZD&m~=s+rgirvfi-qb)z(ZVSH@6Cd6i9PqEGW'
    'vq1zz8xO|xzr!9rZt6JU?_ClK-W&smH!p3O4v^kiHy4oj`A1s|zYnm|1eV$8Y#RD^5#Be5?z;%!>*DuLLiBGQ9q-Yx&WwLzX%qAN'
    '5PD~1@7)wGdgBI^aK>1Nd`iZIfH%0BEt3x#x7B#O*`qLNe0Kr6pT(ZRFvD%d!Qe+s9hwHb37b9mqY>sn+jmXW!{?Wy(!Kh@<c-aE'
    '{0#5epL)LjG)f}Mg?_pU=-r=A;it}e&6xb#wb=d_@?Agnz(?p=baF3;IY-dGh&<u$8&C^9iC$t%x0LZc5wF3dfT`Lx;gdgi2N$Ie'
    'FB5X({rRMQ)H3?}zoA~|Wqdkl-Q?Rbnvq`Pffr5Fe{C8%4nLM|IG=cVF&U!v<8(P3mj1-U%z)2o2!cv9rUCCqo!xB!DOIW|kG>{{'
    'GHc3AbfE5liNQuP6%6#%c4%WHjnz#0yZLhy2AaS$X<viFz@3NP+H0rS%U3UtyU*Xe`t$M2?zhKJzd3q&^7h+l9nqUNQgz@K)|&s-'
    'n6G%+Po9Q3b8-Vau0&hxno7_^?bG~zD#16Y1fM=F?xzxBlS+sw(7l(Qm=t?^C7Ork(e__vq5b1R@PBjs{n3k)XF&h2S|srN<PEU@'
    'vy-<^Uwwc4=3h6aCDSFAjd{h6c+6!4;OJ5)B~7S|!y=SGRdWeiSj(zRE)~RPk!?`LWu;8C5k#|SR+s|>OWq|>g%ef+rx`?iS2rU;'
    'vj;{6K^9JJz6uOMG$3}?V1uwO1P-)UU1o^~K=&wONwp{ufB<!g7Wl*#3-Svh3{;_ZMzijVmuxfYtA=*h$ax0-FD{1{gHc<tXUE?k'
    'zj*b!k(yt<eDSYK<2EN_$pm!efo(8WOh>`JuY`gkce)5sYKg`t7q|y~kRBF<Uhx?$B7-*QrGgs{(-i!}4_E*H$H@#jNCChWMq3WP'
    'tl_+O_VLNVbas8!ng7KPKlFR&7lYyW063=?J0a3L()b{Z@Cm-H!@>DM9hSc~;kPrb!NKHLCvPVo;8FbBSn|QliocwF{nZnEdw_pV'
    'UcNhi^Ze-PaTlK8EgZzb9}eW?yO}lOvoHAR7n6_C81y8)?GFdfiGNH!NAMnwFE6^(SORMl+wlnI@Z^E>9vTPEF&y;p`7d9vFP<DA'
    '?u%b%1q?3E2B`2K4i53T)RWKipr1~Acxw}!sYrJ18$@b+!CBkx=DSi4E(RBu1YNo$IHUm2IQnu_&g$0(<UyLYeSI)>D6>9kem(vE'
    '-@Z8Qy+7^tzxWHvU;6ZmzjTI!voj!!rqs@2MZf9*D}DLZ>O#*3KV2^qAKqLfT8I*R{e=>T1$d@^RmKg?Z=vrPs48#U{?6GT{o9kT'
    '556cAe!6Fa{`;odZ0=!V^ouQN)*A5KKd$P?&gisP$6xZVZhRjVc>R@pv**X5ef*1A-!*gXi@&4W2yfr9*QkgsJMBNLFqF;vY~h7`'
    'O{1IG(Jt^d-s`Wm)4Kc4sqeto{H^p48@a3VVS-0?D^2~-Z<c*;SnbWq@XQ@8);q%jm@|UAU?j7eXtdXg1+IB<wnlIl_;ckQ*NIEi'
    'i$%F#?cJ~T?pJ&FtG&PVYVUrTcE3!!U#9)MmT9+k1e^2Y2VG1pk;fcFbUb@65@)fZQ)@+`9!%EaFRCh`oix=~n<5OKCuThd1r{ki'
    '{9@`|QQs|#sdq1WznFSIi>WA2C(VsjGO;XVhF6GHR#$=3q!q<s+M_D4&1B#TD>(vKFbtW4Y`D*6F?GKRx?cs|uY&GZLHDbm`&H2W'
    'D(EM=3c8yW&QD@7bJbcUN=4*BL<8CPpaTH~TaLgh9B{4@-~hIXP+BBgq|{LnJw%PFC?T19S*zS7?EgF0Dqmk;s@w@Kz1vcy)nIS{'
    '4lY*V3xHXpUDoU(x0O~+r7wzG0c0ejGCBGzypg^}Q&HKn(Ng6<KkvT#=H%r;tN9;*uAtI1HV3mM#xLI&@B|8h2X7QRL|7QnVZ6iM'
    '=r9cjqtW39PK%kelJcw!>2%pavsyVmEeF$w52g!{h_T=p2Z+iSXXW6_VF~$g&_BZ`P5ox8Ds=L!hSB)oar4K~+2E&x=4}MuzdoRa'
    'jsyDL*9ZN<L9;4}w{#{yeup==Z}?(#@Sk96|LGtN&MwdU2ffijIKVika*B9XhO`=ku-hLWe5u)22ce(o5qOD%OHxtW;^N1HCNMs3'
    'RvViGk!Pc?QR9OiE%6SAy)tU5(R_38Q|Y}w9aCMt4<HdJ`!#<uYtSFu*RvM=L8!0iS4aN<9KiM0vjx#VG|Qpw+UCMq@fNGW&7&7+'
    'SQt&eeg?<${A&4YezExVJ+BqtuoTSoO>4oMt}$cgCm3#*Y@*vQKTV#ba^3;wZM{7F<f@mh*8H9v;PLTS2Z#T7_3aId$J60nUh18!'
    '^>xZm=U<L6EMyKL|NA8jqv@xwI_D+yZ(2Q`8qV5M$*|TGd-o;eyY*4Cc=_e(F8jyTjsEK3e?FN1#Rr<y?Q%2w>h^WxJFooSUt|Bn'
    '-`UuQTkze1eAX`bf+*%et&f2PpS^nie8uu??v3D{F@>i9<G=qO|J#56zy9z4_Fw<c|L=eQ&;RfL^S}PL|MFj3$!Bm53^{GexA=1h'
    'levJJk?PX0$VN+PRpM!*W|6EL#xo#!$l0Of@3?y+{Sz+!+&p=Pu9=gD`cn#Z9?~H>u@-d<#@*1JMfpZDy5i!4pZX-{waVOlT<3s9'
    'I(VK*Qpwink`*^3<nW*Y&MY1k_&D>RB=;&i<8m>sI3t9bQ0l830!^WFN3GlMTe$gSX~8gax)@+Mhk_!LniLRIyk^x#W26PfsiMZL'
    'Qg8xzQvu^gt*wflbEVl*nG2v2*uzO303ikbK+D{;q@9$`MTO#BuE|FpQUst$)p3U+!5|z8fPLf%Qfkhnw~+eVW@Nu^xI1EacPY6*'
    'OJ$7;rh29_@GJv{jXv=#k}e?-QOm$V(rOc3jUk32JXbzv6;T_LlxWLO;POpz4K!@g*so-$q=k+i(|L9FxJ`wz!d62XUm}*J!DuXg'
    '?p~MRMRq{VQAVLHw;@QG(CJlj17J@yDtqHyNHBurj0KQ1RYk`vH-MYA?U~6-W~$dOQ=w=gUjFdt@#Sdv82%-kJ&wKp<BN~u(?MT$'
    'c)PW5h7ztRW-#T`sgf4Rc1-(={^j{aYc-;yJ8A-#2|zR-$`0$aOyFX4IqtQD%yvYl?bG)4lP9^FzHIbygf4A9e$ne+{@gmGY2%iZ'
    'uZ4kzEg8uu^GgYZSA{<EPPv*mk6y79iqev6nQih)NENLwL6(HsRKsMM^eQb(yEdX=fTWXZP@WjG_nu4GPYfpLtYbxij@J}`s2P3A'
    'bgJGeqXi~lY?;<<Z(oyZqiwM9EJV&6mCj`~CV&`t%qJOb<w68FQB^#zo`{=bwMfH^wNc2T)TG?Wg8h<@YO^#@ijpUib%fxk&Yveg'
    'xIbl`))@xpnDpfX$=MSE(Xi-OZ@xWx@#0^*M6bU)dUyP6UWT2I9`iQ0i40!{LxPA4DM@CpU3^;`xQJ2Ce8g-CWVYDxFuRPFmrY7^'
    '){0<gj|$6C!ORR(9OhvnSKQ-4C0zE56l3G8EDpw?oJuv@s?&7)OuHtq(Eam^3^zoynYG9#N_QMQj#sU<?0Au5x}6H~XgmPPno{q>'
    'w!06%@rNJg7yKS#)pEbova6+*{qpZs(GM=*?NSM9_9jgOa06>vluM{#_fg|)F!(W?mXMduk%Ghb5R+%?B-8COyjj_vIqdmdLi0du'
    'R%|DYK3wy+1rsV*gW4!yg=mchHUPk~6mJoBrRKncfWR6LBo81eDFvMJ^j{Yy3i7P3ZK|Vd{*G48SM5D<vY^LHVodlXF|RR=4IF=#'
    's7223C?W$08U-uRHOb0LvdqX(Fko^5QznHI+?@2>@coCT_`^B5=U~<khtt{~93Hm5^x&qxn?bC{?SqZ0z|Y8rb8ootyL$_m^s>o2'
    '51S}IJ{+8$r4I*_%3O}haJe$`jcE5uT-m{6`ayS6>U829k{xZ(50mFfySw`FOa{YeSJD<go&2?txDT$$+xYhSm>ia$No^xNn#k<I'
    '=2rbVOq2Tn)Qh`aI&Sf^YnyD0?=Y#R3&W{p=&Xq?9|kRKoP!(W+KPrNhPQQ0i4egCUDfbzMrEVnvq9CY1pF|<2y`X*8UyJt%7|#}'
    'B)!CWIVZRS=096r23pTk{qbOox$_SP!0_k2aU)P4{0piu_-TYEdLQT{P&1nU&}!C)XN_DA9(I<8rGIc9J|4t!aNZk@rVGvm7%erM'
    'NSke{CH&ZJOYct2qJMdIHvMWi8qGdOJeJNWZrYWIi4M^&luv#$8s{<`cDFF8_7|P;&*Mq7Y6_U&)|#wCjDi6n0NHAJw9X{Jk&02T'
    'U_o3)Z#^ItW$lE48GIc@5}}mpa-0@R2N1Wb7k)8cFDhWJUWq9S_FaU4TSCAMF2hGL>5KrhONQ6zD&SV;(wbO6!kMJniRj_h?PTpM'
    'w5Bu{;3kV-x!W$HPf5(uHZ9fhlK;BO$OXu(@RNV+^ogs*njg!sU(OCF1LC};<Z?C+{{Ras2cz=WOWJ7^&JHMmw9iaHR+H;;VRQnx'
    'MrKM|5346tDO))1AWV_bcr+iFR~G~0;W+_r=unx-0xkoer&+P<_M^|tcG1%A$xt3(oEH}`_gew)uoZB*8@q!zB7>R`{a>a#EhnAW'
    '1sWrz^}K}9CGGNi`ue-M^9?Kd9Ol^3oOXb>v!~n6o^CTUx=UTDJHTwxP{*LBXsvieDsp!)L?4pKJdGc#8FD*llO{AL5&VkjFFM{R'
    'fAtUf<ez$DK#lGQ<u|*#rgBomQ02M(NpqWjH(uVpPad>t<-FxaDWub~xD%d(Br-3*p2{%uQ`LA77geN7crkYZIGF_n@PKL<SeSsZ'
    'F~O_m41S99%9YBN3+HTrd9|1s!S{Vxa4ZrW9nQrU!-LH=<9CuNmSeCQj!)+RI+Iw{;K5aEfN~8F2F5IWEk)&JtG_#~`?XcLFEJ7y'
    '%59wJE(`>3O)4ivo7xSLHvF}~2_jGisb!W)1MpZ3ec~0K-xZskb=H=W@c32?WY(DfK^e%b{hta0xy~CN3Z+}V4yL;fX2#|)U3%kc'
    ')yavB$V~YFvW=`pBQW)3k}f8ZG>|$MMft!~p?nHCTEVK)6BX{Wg6Uu}j!AKMm_9Sh^)S8AAXjn)A<2ktg}bGLK!WFpDI;iI&?}%a'
    '2AeTb;c10ue26jzSNK*ieW6~r!*oNN&Ws063l3;Bgbe;=g|mivK*fUByX3U8q?^Mn$E-MFfeR6!4*+oizRmgEjbXZ24b!cZhW1i7'
    '|M2^U=^5V2$Q&bOEay%d8Cg;cycMpDvs^f*G!_ovO6SPHAXv!oc13dQFq%7r>AN(P2N>sHx7v0$dvY$;zIgTY=tcLtmv2x0^z!&w'
    '_vx!|U%xnhcRV?6*`JCsH-+IKBq=31nVh_p1*nF^KgkPc6@6!YRjy<yN_HIM7d4Aqg4Td?q1*B{VK|2LBb-'
    'RH!S1t)zZ-^GLf@Z|#@E2x1ImhozqIP!L3<7Wf1i%UA=*_Et%+^dy2sN3CgVQ3RSGnG6D4r77d`Hrh1uU$u4VG-tE(74ZL<VUN0{'
    '|=69LRSXr%xjj4?5B27Ioh4#9XCm5ZL&Li>y-Tf}E)gg4VMH>~}v<J%7ouNFYNOdfK1s9A?rYgV@`)GDl?4Jq&~@N<Hj0(Rj*8)9'
    'Z9$PnRaVc(9^t{g_E-z|^aM}|2NmRiQ0<Bf>(kd6CW@8TL|kut!?7-16{gh61I!5v9Z6H8i;=UF%~AfKcJ;FF0{5)T^ywa_T-9!%'
    'xc9ll=WZMgY{=&|JN;AsRxqt_v#NiGYM=>j2AwiHv|u;M_7V84l$Srd?E1fB%_lb@l;>$s70BIEApk!*22a1^mJMdptfz$;7(^S&'
    '})Id~<AyW#Noum(`zP&13U0@`Ywa+B=<QG6@lIIYs{m=S11d(Xi7YqPyeNbfwi8suK-B!ZMSI2AC-70bcMz)Dp@B*_uM_ynR%vBd'
    'dw^Vw!_(du7U7`1SdGzj;K5?PLz-9h-IB##cbFsCTtd}$w)lojqer057vRcDp3Qjsfw`D3<orME|kaCJv<G&sA2iRWSX2{zwv7N&'
    'H^O5rs8WUFs|J@;UH^$;FARIVe0We6FrdCHLt_Pj@%<|ilENIuiNW3BK?YwE$*&94tA2o8qLIXy45hQ)&b8V4^%&fzU>4<{6KRm|'
    '+*<2%~vGO5JD|I}2Y;})wiIV(4vP`_Tad4A)~FIVAsN#pwcc>NW}P<Or=uSHHPN>?I=z%hR{;BW-skfJ%AYn?47!9!cF=)N`t=?t'
    '2HfRiP>c_bg0tV{cCM*D3>`)x+Q`8K1~zzj1xyF_asB`8z8w*Ujy10Y6QZQ&kOtpL`PE)LGi<lvQs-!e9bq)onBdzc(DJu5T7G%S'
    'rr0c?wtE##Yc&>0_?{Cpv)YpSSLV%kzNQfa~HF$)z5kgoA~CeW%;%}IjkOPy8HltVPAsMBQU_FUX=Gfq8!bNu$3?jMhy{!_D5^XH'
    'S-*Y4ri_3^)r&Sl;&$h%*l*3hq;w3y@!4*@<3LlY_MPl;L>t}|2c9W}=493_FkSF|c*V0u1-;{?Z?PAoo{7Be|R@EJ%lZAE{-qRe'
    'vp?opOm`>OTAOsGIeyv6{$#R1D`>x03ES-@@Nm?~{3Hz2qOk+dr!z?&jC#H=NgLDxG8GwbWW-V5uSr5WX1MidB9!42seInWD1KGK'
    'FY$=$%O622Gik8S}f@F<w*(QEC2?y9{e%^20JLqBZuR={*mJ1D9)QF6y@fH$YqmD)yIfSrTXlqTCbP&wKgn$bEq;jBDU0nXE^2NY'
    '-6`n5gV>}A+cok8Gtg-L4xNSOwFPu#}RG73PLT5^=eAl@YokE{Z~9GI2CRMQe>tUp6_Mp*;PySq9wi4be`nPh-cj1tvz@KQwCLQ1'
    'T2vZ7xzVt~wm><ABD7Y|zlDYTeolsT_iW7<lexvJFd3Jo|Qd=jis2_}J?GAYHt^BH6xOhMUNtc1_1N*5xF)l2K)jRXR8%3?9_w=d'
    'm7qv2|mM#DXAl~~x3bFXTR1pB7j%+cWmJ?*s*78u6{7F{mDKp;iJX<E*%R^d-s=H}>7z~_K=yHjhF=}3c^fO$CEb+|&U;f$k`P_~'
    'eKrjsnIHO{*ZT{&#qe5=>h8enCoIhR}txNYXQR%<xx@P%sF1-Zuf?d6)^Q6yL+*zDv8>WzX;NsjXfr(py!d+R9mEFE8SOqAlS<H0'
    '5bW2uvBe0;H)^3NiAD{d^?3pRVfW-r)$qJj;lJs<D|jtdi=4Ct!ttSRtS__1dqYUNn1rg-=$Te!;rbJnOJ;qbNEwP2%f6>Kbd0ui'
    'lKENjDPTX#TLI#){#A<^dyo=O?&iG;4zMhNtgGRz6(KX<`qm#FW)aoequ4g5n4Knot;1QrFSBMi!=&~K9oQP9?+YAsFH!r-PrYqb'
    'tkM-HdY_S<K!aLZ4X|CU0{e9p$*3pERkyGNDg_V=upXbi@W`N%P@PCMr%+#^0Pa00@R2JV#BKuB4a>>W*1#ic?J4YCHG+?^zvHI-'
    'lEbk!ldW$R1;J>ed1fO||p!-`g>GH)3`UM1=tjN`yULX^M&LIM7Bl9U9)>mXBFZWvwT@vu!>fyk|o)jJgvr&OC66O@h+C>tZ77JR'
    'AAK1;eb%wuXYcs#fyg((Vb1mb4OLmrP5>%<w|QPOTM&iII$U_{}V5YCm7V5o@ZbjOM+%<zx_@GXLsvK~<-!5?cc3qnDq^cC_mJRe'
    'C%KjaS1N5UA_D>DH|&l+Y@1<(T|U>f+>gFnSer!)`-979(E<fCFz+2+bXFTe(jNK9>aGICO*+hrL5JE3WvMFNNjzyqlqxBvznGZj'
    'WzDGE!A%9c<76r^OJr>XcHb2O6#L(}k%H*T)U7^_xov-S!^(mvQWYp=cVa77lZhxSA;7lko|X?@BRb$J3$(kud-gGOeB=p4Yy7zl'
    'E<6U4SIS@9;4j1XwLwbm<lgBIgD7Cg<uQM7#{SM8i}ydx;Nm@<B)7Gnr#z|>@;sy0`oY^lX`-1TZ)X)#;xocY~2{r$d~y$rLLVfH'
    'f2?qwKO1Lhd24fYLOP%<zzaJN&$#xa0+sbon67);?-8YfGMQHYw1q4X9zm0=nWdW#IBYJp<}rJ)rIm9(MVJUOAEsYHn$Qkj&b=qb'
    'Gb-c^d$HVcVK1)k48>3uWHR}gHM^8S9|;JstI`?|#8CK<@UT^Sv-5gvdmnV@pCG9=oV!{Hjhokew}pgCI6aTCiu3NC0RCU-S^8E7'
    '6fiQiBLTDUdiK4c*AKr)cHlMDp>=tN|qVk|3oG?xHPTo(*EYZinV<qw0K3Yh_H5YQ<V5EG6xN@nF9Wgu}k*nG=29UoBL=v|K7sKi'
    'OCMF;@qV&ru&=y0!s^U72yqSoMJlOL^S0bGh0wcIfG;7wb>2;d|G{2`rtgSSyq3FU#Qa^MIPHAwi@RKXB=0#EQV16bEgUfOw0*`g'
    'j$2C{2qAk_gL-(rtW)j=aRX@mqN3q#w1ZUg20tE>v6nF7~fK-=6SWQi;_VmqUC2Fa8wpP>wd`Nf3Vg$yJ%*r1~j+%o1%4Td(ZIdG'
    'R66YU5A{vfu&5hx3wC(8~4;jNeO4;)q_i?)1A8Az;`f#_mcomt8RK{)q3B-+LdPRy81Fj{St#(yJt7MKJhB31$uHdNaEy9^n`7BU'
    'c*D`g;nba9m|=e}hij_F+Bm}&Z{qCu8n&Xh46_G}S%oiBy-o}|z%U;>~GDHbjZ&%xKAR?9$3*F|k41IZ5ft-&wUN*PFZFu^b%dAk'
    'v2<%S#@_vvF|g$l$w%t@G$ru`b+Si7wV#5($VEv_^myR`=Nd-3>t4QQ_c?KPmi26PW+r?^D;4Kl-XFn|S+U4TOi)65|73IUsOl`S'
    'P)@zEq5Y&3um${}i3GfBO_Lk;NGtvEGA@PHz$auKzK`NHop$>_K}Fb2E;97j&THeN*um&<7rj;IA~OofS0SOdCt1LR#bpj~3Ydk1'
    'v)b%*ASnRK|5@Zkack#5PLn`=ap#VUn=DMvX%n1nwll<T2!YVZn)2i0sm*e;>n?_UFwzoiB=e`)D`Xh8CTG$45=4XAK03Y;E-Ibj'
    'LS;ifI+(E<=u$yr2c;0Qntf}(%}k)=YrwV8E62cGY!0m-|;W`BzY<P!p<cW9F___sPZv!Ljj01L1NY>`_CN;^s@r?zF$MT%d-rYg'
    '!c4TuZzuuWUR2;eKDm)Zl?ISpKEWmSaPqhyJ`t0@VFkA*c6^bvFbpdxC(DlJOj@gX%JzFq^8TS!1rS-@JJixPx@I6#unDta%2W!@'
    'J+R?j_1i|5wrz-mDaHSAYsS@Hj$VG2e#;hm&lge`86e9<{m42Iu;^MOc2p|X*Qp?_U0t`etY(p8mG0SNWNl$c-&nU?%A+jb|ATrU'
    'B^*eDsV1Ra6jF<>-R>i__Sfo9cMYb*W*WXLdG!2y$Lj|6j?fmne*E+GcFxdenzw^9PqQfl#FJAou6%1yx2DpUHe+#F40EE5`xbnH'
    '|+2lAXL`ugfJ*t_*fS;~VbFjO~4Kz#XD?X?n+GUyTOfzy23bag{29f{|Rv2+dgw1=)|(lH&yq!iMx-Vda?21}3z_HUGHeD1cHbmX'
    ';KTuDKGdnxF5;`sMc&|V7KOF?@nX!lZ3@e*jE!hQ`W#xCgOD5@$;$P80a$YeBKtg4O0OypX53@pt(P!IgOYbnUzCIwL*Um!#YzV0'
    ')opT}UP5Gl=%upE;|hDaXC*^~mDR0@>lTVO5==jv46_%x-U#n66tDQK6N@ZN#lIw^>6A_Xn?;4M;6$sREa%?*erZ~&%|V*~|}uox'
    'K;Zv>YLzpEB@57t}|vJ;(@MwH8wLEKA06VRl7ODRZ9Pcz=rb|CdYQjofn6qKvQ+^*6%gMgAipP53yH44Z=0$?ICOC`ZSs!7@=cqf'
    '*P1FC?#%wDTIN<r#Qu$ilyr6BDL+(wn~sty5^?rhSr$YQL7t2eZF)xn^d_XI=WV+|8Q1r3nKRr1%i0|EZ3hi%%bJPjOBp=4I*qRR'
    '-Z7NtzlJGzhpcr6IdGMcG;sMTg#Tvytm{ff3)qM4u4rFo{)ZgtsE3IbRUg3fw_k4vB-k?781y6U}J#3FoZoXnz9J}Jo%T)-kIho4'
    '|MTh7d9xEn}=E;q?c?kokV^->VJttj-S_B9u!z!;q2@ce-!V54#_6rH`5;Fgxd;=l-LfseA+;?r%VAhp3oc?L|7;9|%U@C_`7?o9'
    '$x(9tpu`^KC#a91{$ED|ZW!Eq4Il0kczWJ`!aZ7u~_ZdOY{LQeOZw7X62R|*29^&poHY>zI!q&vKs%Z1Pv&{(GI_J&szvXU4t8?7'
    'w?p_xtvg;LlJQqX+d+fWJ;9m)WsHEFIlCsh`*!xb!+&G*nXDae`*FddVtg&-@XwT%QpIqsd?S_nc_7b~%lq(^PPDd_j&_xDQBUJ2'
    'SOL3<@=_ezlG!Uj(Y3ZNk{1cQ?cba}HbMOm0&@ktg~l0-xYic_e8N-EI(EVgE~V<iY4^fo03oF<BpVcsDnPPa(Wz*Xy1!F0;aHk4'
    'u=JP~c};Fy@%!jHnQ1bnAIWhH1avfo_^+9f2scU-ql2@;zqLCZaOixPxk!l0R)I3^&g+#}{-JS!z~Ou{1wW$+TE1>H>sw+65l808'
    'W58WGy>^8+n_CjHwfLCs*_V<P8;#@(wDr0;exjGIsua2SSLL}rSP5`aHM4O~<K8#wrd1W00)frmIvUa3Z#1ZlQj-%$zDcZ1EhYzh'
    'Kamf98oF_+=cZFEGT0Ey^aFlB)Z+EAijM>o|7tpL%0nR7tvF?;#)rXYmkt&(=`plK@@K_jMTm1NQY|DJN-0N+YgFbiV^S1<rha5q'
    'sQYz4ZwfXm7eqKhnWbNV4S1)24mg6uX|YXL<gYydZd8iN*r4ONM;v}n5n#t?>k?o~xNNvudf&76QO6Av;liNAb)Qjk>?Q`s)0Aic'
    'q^Ac4@!MFHYrgfb-@0l*x1UNMrCHo$S1fOTFt%7AB?F?6v3Tn86gt1YD<y}_=as)7JY0L68P=?($cXXz+`Y&CR|Wt54og%CV4k?5'
    ')nLEbCW-~!LYMiwB0-r``GSS<yi^-fNA1&RBXf)H6j>k^Q@6WM?xF~{*2;^H~iQnU&r29!*rlr$(Bpf|qHp$H=+UnvDG2EGjshPe'
    ')Kpl_~6oi%-h7DVUAXkWcGb6KsgX+hp}ya8#{Lax4G3-O1R8!?}i=4R^?Vu!3Fm+G;QC&<Wc<)Gh<^WV!sdpT$?2kqsc-OE9U)J{'
    '7(#tgui5P~tL6>iA;9Cf0Jm4ZfDHP`|(2OI~8v~<^z(TMC}*K*LU8-t{+3=J<pxk1$IomI4vR^<xLP;{n*G%V5`=arbeDGpX@fRB'
    'r0718+9m4lX}`wlh+?GP5;JGQ%B4!T<Wx<wAU)`Nd(FJ7mvp2eGS`FVWSi`^+IpOd*brG>T;M40-GhvH?*(xhr?XuKS}zJSdKCq)'
    'LP3d)0i7P@!ASKlsJm;U=+zjS-&VKTBaQD`uH|9JM7|Jc6w35QDxCgNoZ&`)|rmx}QwwnmtEPCyB8sffMWnN&PoIvf(W-m8)mYs1'
    '~y043(Di3htG4)SFx!^d585(rDTbMbKz7d6Qf-}mP5{_5Wl+-mvV503zpj8fMw!p=;?W&kV%Vi!}iq_2E)ogEMZtgJ><ADq)^Iu9'
    'QOh-j!5f8sVXn<th&eR}}p{5a~3y6-XXx*zzpnj^+ENh%jAPk{XK?PaWQiH3_SmE=$(bF2~0#AYKZCJ5#WASqA)f+|LYM`390lmH'
    '9@>p=L<-Ym5woejVxyZ=6jqgCw?z{fWa!ipcSZ$Q?9PDoh;SQiw+87+VVQ)mIi#B{NV5?~=xN6CH0C`dZUnX<*Ba8r7@0hlel{w3'
    'k03t;!_BjK$uw~xfCA~qNZ*i*0)b4+0ZRPBS)Rwa&cVIEG#ML<D7KnDv$q>ccJ)&Lr&jIk=tEw$sc2ks5V5Y7n4moQAHD-8?yYK>'
    'vtQql&kf-9CBHU_8+RF;@$7_bPmWu+1pK^Wl7VY-+Y5G5sDjS{4W_vBu3u2;6|V|U`<uG^Oe_S>X6i$$z&hoL>C8WjZiO#qVt9<W'
    '5XNsbUBGMpoKx}Yf@u+<36@raN^Xueo4BVTIA0uUTsYlZ@#TGNabC2ZiflCNA-);tsFCS!nm19V6iD3uIU4_}`m_XwAmBXGUWDFW'
    'aHW@$^asIkzBKHfI%$5qDVm^AFh*}m%6>ze>ziolbr$qH5lh7UZ8zbd*%GXNtQA7Ek@9vPv_BVs#FpVP4&+Eizkny`p(@$t_eSGB'
    '})bF<sJrHl>Q!z^GkKr)9%sst{T7eLFH?;8CF*QNkbfYvb~9LsoAR*Nyq2}CjRy40R&e@=q_%26@;79V^=0qYy$S%|=z!6GOiII4'
    ')=H^Bp5(`8f!SP5j^f`}OkIht};OX7ckXP#HK97smxJfJ42OA7)kT7fq3+h@qC64p0E0^RtiGUbs>0+_F8E;%@UjWXm+IgLZi0+S'
    '>IpHN0RmW9b^iZkF6%M*Qcd2w;}u}d|(KFfjO*R^5k=NmYxT9xM9a6!or1c-a`Ai3FURZ3_QWP%-7S}T#1g)WE;&hH%>hc@};`j1'
    'bCgUk1)@HN**0P*zp+AsZhgIJ!kQFK9x4T4jqaRffV4PK=!z=i<e48((MiMeDlJTWEb^a@B49!rb1@-X2(S@JYkk>YhdQV4Z}0p0'
    'lX4d#HU+|n&&EPzwzpy6Q^+7!6~a0W*4krzXHVNuqqh;UV-&OU-#u|&rOer>eA(C<}J;1(|D6<~A$We7^Q1pfd7h1nGZB`!-soK+'
    'gH;^-KKC>j#wYLD>pnM9iws9$_c-HQR7)yJmH*C#Ju9zW|oJ$m{L{`36g#c}uOk8h7(zU#g@{^##b-W)%hV~&$`fR+q$@H_>QPb*'
    'JR0GwFNZQ+<w71Mxn?iwX^od5Zh{0y}|JO|i5JoOE2X%03F`ShxuDTR3P>gmyo?z7|XyWjXlQku@fXw*D2T|3?IDxe?wc*mnF{gX'
    'eQTWExFJR*np=*c6}RnzzqcxQ&GuWNRx5F9HN5P(v~Iul91&8Z6bL0t=6NF#2A=$lg(&Vd+!kivFBn@p>&OkUGo^|R_eIzv-cqv-'
    '0vEoiM?$iPgr@cjW$6!62+t)Mj8VB!%L!MQa=Gg8oY{v|C*YbQY~s)l&hcGly|(eUxv00{4K?DZdCd>o$+`m|57`TdN)%_wJQk|X'
    'Clq|>%cy09E`#k9ZZU!GsI7A88nGu=AV&!HVQ*<qcDJ&rENy_U+_j_8Pqk<#lYPjWSV+34d4BiGsn(Dl!)!Au)>i%RS;Ct0D**B('
    'wT2qC10hjE-muv$;sJR{gWkd8s*3QS^%5~;l|MkaNuo-A8Je=s};DgRqT$|qX<JsV35qjLWZ&Asrx4|_!1r1eA;JRV-'
    'sq7$tv4bJiLY<*yQ8TTp8x;(c&ReruGX-vyjwf0gE<8w9`{1{G4z(;_r!(N_}_Ve&_cW_bq-Pv--A$etT5a*ZY-P{88F0FW#@njj'
    'L{ipR7KbCGd9{{sVzayiVy>?me_+`$T9}h0zGJ1b2Gv@sGs+Ona>;llbGcjXY2T&UQnl!VPlIdXFyi}N;s=&)v_<hO_&3SX38-Sb'
    'yCJ+>Wg*Txr&ZEa|Yi6aJpd2aQs>UcwR=}$OPc8;v+Jq^eU9{c^5LsGC(cl?yvfOA|HUsXMqVg-h{`?(h-Df99e|q`q?Yonw-IuS'
    'rN8cZvyg2$JJp9w6*C+4bS|?iHu$*H^NJuGXc`_*BL+G86cj%^Y(Hl2nQ@eik>!OhO>iP4Nrza@vIReJJH%HHoyA%H~|N2+oAHR8'
    'X^6dESWXdkC=DX&kj;0HcWRVW^8tkM}UT(>QPaXu9)^`AqNpA$3@-amtFcPK7kK3;1!@H0|R=THQ)W&iPe4{YSG)YR1mfwj!lZ54'
    '~q+9I?K^Mjg?E_ORSK*0^76h>>vlNr9Pqf}nrX0pI_tz@7@0fbR@h|Ui0Z=IaJo&)__n$VBZYD*T48au!Qcnq_bSBj_J8xX7Dlrh'
    'SSUq@F^oWQaG2Giyy?5{ola;FJ44hj7Bysdz_xY<g-yXeq@vq(E?~h)5cl2%&xF@>Y{G!0T`>wqqW^wL~5=}}%nV3hDpfH`vwefS'
    '^zrxA(FsY{Qu6^y|+v;%eH%#PH-<{!?VW|^sZi=vO+RFtHA*GVQrq&fYdkc0)OV`GLt<;)j1&xpxakx^eC{KO@`)gHM^s0UQ?a|A'
    'V=f`i~t=wGWnx)7h0G|XnFs&I{MtMmQMRV1hQ63)2X*vV2xug^@lj9C-OEFND)^MlmXA9l`-OGP^`RZR@Hg9}i035^3)*_z>-4RS'
    '%%Uf%Ce>RBd-7zf*!vn%)jphsOQYXJTetZ0`d3sKW$t7Q2Tzmgi+5i9_57M9wtZ#s~+U`F5#vgv*n=eahAUK}^G8Ch9bQVr331+g'
    '%ByuDXxdgv=Af~Y(>;Q&Z%F4!k(W%Jd_REr=?Xu)ur{gWlk~=B-H(ZtsGGT-~x8Axy*Bo(A%RgMwQBB1Af>>pIa)H!l2FMWM-h<D'
    'eg8+e3y}38VvJDZLtZ2~8-g(rRftn?hdee4JF5UXABm4?0b<*g=brA&&7_8T708$gGr2Obcld3{kG$oH2R3vR_5LKznONRZ!9<88'
    '><){1prga6-8(+4r@%7Q$xAVJ_uiu5iDFXnV@>eVwlfXkUHh8h~m<rN*^qa%XqQr-A^F9J7hbk1Hd0|Fwbr;606Aq_UUAOa@U)%X'
    'SBbk5C7U(;N&B<P7`p;n#>&J(K)3fy9U{aae_eS&S4x(8{Y`sI8Z@5GHkFVBWp=uVlNM9eF$wp~fH0)C$n;ZA%Fk9{eS1;@+G@a&'
    '@;cdHQJ?ro$G2F(tXeyFf5f!U02ukp9zQQqk+Tj~Zv<Sx@NDS1qxpgO76QviWa1ZA@S+4(_cF8)%lx>$q?zBsG-lo>?l|{hU3QVV'
    'X{1kwR_U2JS&CERzE+P~q=Z~52764R{k#^@*Wfj0)O?8XCvP<<^bCp8DK$=u_@}yZv4Vc12g}LWkcz{F81!&v@8L6bArOU0svO^5'
    'Ia?chs@6H9f&GyZjj*{-z6;=+a@0^(m4eH*HP+J(hwshNXOuoh(IdFFd*9VFSv^=V~mx*Hl5!r<oDZ^z{1GLNFBE${%YMPt(%`RH'
    'nJsHXajPtJxD6{oNlX(69{jfAUA!z89y%gpjO~9*%mMlZq=6e#S+5ktMt(nfl?o^`w<=TGh<~K_vNj9gMT=C&LILo7!aMMc4*6R?'
    'vUvpUQ#_k}F$e^zD&4o_v0+qqv0(yrL7**~*ef`~)R=BFq0joQ-tUbRSy`4whb{=(`InrI~RMTOG7U1SmTcYo}-}vt6qVzGthv?P'
    'w(Cbel%4+W14&$UzjacbdY@}Bm!~Cp<&C7o3je$P8BNX50VN;zcV(jvy#f$ydZ0(*X>mc9Vmq+hTzCWfK6HjdR+D){#`y@!TiEau'
    '7fSu-9Q*(4|X&VUWBWw1Iw@7mVP?LC~03nhF&2%DU024(kp+GILIRW!yf|HC=jN`m=U=+)Rb2h->CM=}D8Wvm)rhZn*`U1dC8AS0'
    'r$rQ_x&RN0(=Rmu7Sk>r+s=>32hED^R761rE<!cA1?o9aFy_@M0L-C>9#+LqWZo;xe4~d$%5Eg8XDasa1n{z?h=q|$?ZK#$ztLXG'
    'lb__nTc;L0b4V!HA-jJKjTJk?SH<@+BC&NvyGm3}7?{IHxPr12{5pHw*E<IdF_LY@_Ih>S};MdY5I-w9;HFWaY1FYx3Yf1)ffU##'
    '6q5+A?>N8Au1Se>;7k9_+GrL@m->p*2X;YYJ{Dd#IicpPrl%2p!rj4Z(Q*_O?<0%J9jRx<dJ(D`~tu8@Zs@LuK9r%wWrG%#=Hvp&'
    '};h?JIJS;O}!V4RU;zb$SuP7C5*U;YcXq^_(X}y5!=3MWl=iWRMtIoYS#TlR7h^FrwzgN1dRY^@}EL0XEdSB4*w7IeP1b>$!W+<i'
    'v?FH9(pq504Ibz1r9@QP<_gxyw1B`PUaVPlp;&ON~7_|fR?D+fR7q4D_OM6jXy?pVnlcmbZlXD@r-6rzg%eN<gYPPbx`u6pU<9Em'
    'H^OyapTyx{4DTNC|N2(OC3rLO)fHQ=jjX;l8=?ziA%(Kc$R>~eKDYHMF9!a8Pe^2=l_)hX8>?#0n7-tEDe@gP-ZZag?(7fHJNZ9m'
    '6>vJS1R)eA$udSdvtaZlR23N1vI$FmAo~J;~B1}G6&K!mw9s>>n<^hL!El0vGYk%8OD0Rr?p|~YUf)YUSaQX=tg2j+k0U<CVbGpo'
    '$j?%-FL$bL@Mi~IKb)iHTz--`gh2cvr<LDsw(2ZMhQa0M;P<`%_3JwU#XH!hD+|rV#C>T%7R|AJ$!3BzxXbm%9IbI|Q3L_p&0H*A'
    'M>j0$fc)mr(Op_Q3nXYU@t7y3uHBG5RpDcokWKw32z>=KEAzBXD$P)sZ#YfzQ$ri)UN&wc95#_u)fFx^Nj~!_XQBJu@%2+9Qt3WG'
    '<k#0zXO$kf46|-6!Adq~HKn+@2K^L~-1G^P=oK|T~&P-ukPBFmbLj{@!6p@tMR?tbW99^cITgg*uMHiG{C8`i2cS2_wm0pws>6M!'
    '!MyL68#Hc%fKStequFPPJRn3uYG^P3|gatONn$(Q~_iLQV!8tnmM%e^3XYj~^)y$McAGqy-;!U|S(PFxj1Kezu1M_-*1SLC`S?-h'
    '&H(r{;+1yhr@6Y9+h?Y*JTA)lP&9><gR7cL0KiekAjovmb!tco4uStxslbxV9CPrXF0Tk1*C)#FSa|N~p<wB9g!kt?#4G*PwG$s{'
    'qq}B{pZo!d)HK@>j2hx5A(tZchZ@vTR20TWK?Tiky%LMC^ocxG|htLV00`-zqbF@c-2b0(r3ynXcL;pZ)W_O7ZrXKW`#0bo4338J'
    'arCy;Bk}c)b5>C>pga%#UnhstI8G<SBtvqYG4%qOLfpP0D5+mGwG&VZCa_`vge(~9@St=R#0TBWOL~3a=918q68pJi_^g|RxsFAk'
    'Nxkt=e$qSr{w+xL6o};c0rov24>U;)bOk2_4u^hA9z<U&A*1l@JB$HS&MO9U!Ok4n-NqhrBtKnG@8I!XqTNAtpl`a8cbXq9Tx;G_'
    '~QqJ5-l38E>wQgA6a)(I)NTDs3&e7%r#D&bQ%zzoPX2g;bQ?A@7x(LuIOX);3bI}!RE8s=8*F+iPy?F5Et-$HPu0hc8aZxP15a6^'
    'cu|(1#Xg69Cl$t@qD<uR>Ox2>u`?JD*F_lvW$A^<;<T_c#cZAwXma&p<+M!z-!BdrhcXvSf0vNTBMMjBO11b?Qj*`PAXAugaaoBj'
    'a{Iis0fY99CWtmBgSS!p3TAPVU0R>dYn*^a&C22k2498O{OJx*Th4NrHt_BHgBj`j*0p=-jD`DoUQnyPp05SnE&#5XoB7LERK!!3'
    'y0J@5(st16Lv^y0u91r9mV+4-1L1K<)VHQGv`_e6z^ORXB&IslCG&N##ugATrG|FYGIi-sSiH!`P9MBDPPlIuBt}uI}W}<++$XGB'
    'NfP84b3K(Gmewi$G?Lwt7rei=pY4_hseMWaY5E6KnyjtkIuFtTg$5x6oj5nz=E!roH^jnKGtfLp}VivU;xxH5NJBk8p)S8`~^1da'
    'FrKWW5O2Pso!fl`%)PO$$K47ni$k8XE5SG26lu4Fxy3G)XJHylD;`VCIUai@yHJ_+j!%P9#Rw&Rp<>^k+oViFU8JGjyF=JIxg56?'
    'xYLb6~f*_R3%uNB?s5@3`<gK@wxJXO2pb2oJ&dUgn-~ct?cj&SXFa<|<nOI7}$>}O7FSy~Mf+GlHa`K<MTC+>Qci)ihR=q~%OgG_'
    '@y9nM}_yr@Pt#tjnhlx?TC(V?oBoxB0`+`0Xcv?ivF6YC3*US}e`Kj{XRHgCLt7q5_FPL53x_gvpZhy~ueI`(5U12<{Uc$jMPaD_'
    'hER2M2D6X=aX=`1!EYPRgD4VUJiyR^a>AUGOYbw9q>)x_s#u8Ft72r!Fstf5Pya0e2;Zw93=#1`12|yPLUYJw15iJlalmr%x=~}~'
    'NOOYS2X)7RkaE@EdOQ1TAKx~1p7+eh(o+s@S{GL{zaB$igAWAD<F;yc#bfJ8pqCB85<JKLRG(^v~I4~J`1s((#glA%;4|>fLrR+r'
    'u0Wz~9PYgUqTe6vlBdbN^M$N~-7XJAin6&smt#+|r2FAEvl|eWL1ZH%&HUsTh%A&0Vpi^wnUx~Ej<ddW<fLegwfMYnv5+Hs6WDZ-'
    'YGLssukz`T;EfiJ<O)2p*Vyv_Uh={Hr$XYv4&Qd_!;Il#?5>zT&RE@H_3{<<6dYW%>!z^<vw^xJSb9vt~Ob)c~#0c;?%L_b~D)3d'
    'NIPg^>+JbTxN(tzQ9&i{KP(2rd-~j7!x|R953^O0^Hj`mE>v(Wzsod&qGKZe-@8FVId8JTYzeR*~3~li7P4?jHw}=?Jr$y6@wN}V'
    'R`q=gs5r4fJR}zfa`cB#3i>u%7mD#H=d-Y|nzU*Fo@tC#|0U5qcNLfU!F=s|sjry2*rW@)U%WwglSvo?m44sb^&bkb@Hn|~ahw96'
    '%du3qCNfj=lqT53lczTp{=Y<pzUVv!3=LNx2BK}wlXGhZv##gPE(oaV66IEXpgZkYs5!odOymutG=1y7aoV9n#UhBbI)E|RrB1NT'
    'Tgb1%MKp`bVFa`;tEckRaE}~fV91#GK#-~!Ev&O1Qr{ap<t3UIgN&J@T4~=#^?EHSzAMrrykGPZiL&?-wWk8KNRJ!iDfGBH6dB(v'
    'xGEaqTE|SQ;0DC%K;5q3A9NG#Qc+q!Mf5e?|v$|z#4jg<;*$2f1g9ptr>lB(@H<b7^Si$JZD;c8%^hk8k1H4WE;#D;RYA;_ZD-0L'
    'nVVkys5;*wCNI7E&r-f*Q@T$TWSB?NoH*n~LP{(rhfY3V9-GA_;U~d-i7t#3v)gQ~(Un=XjNtcCq3G84gGgg+7Y|o(rs&XKHN<<9'
    'TT$L*DOHv}hXX!JoI%Ke9CZzie)gJ{??6}#5`Xe?_f1**gIFZ4^8RaDdHKOC%9M%CUXroXpfoKT@6zU_udqtpNL0Lwdpv;!)kJv!'
    '{Q99D?WPnLpfir;QXifv}Vkj;dSOV%~9i^rQD>kt75G)7GGyqQ`Enx<+#ig=xrTXK+q^>SYzPC*{+Lf$=K?4za6J38)Jy^Z*V6z&'
    'i$boWY5y@Bk3`=*)h$vZeF9AMTt^O>;yA9PJ(NPlAL^davuB$)z-eHU+$R@kxl+@f~D>vZKfmP<DK>M`d&HXG}$v?a!=E|SRK0<9'
    'R`}|&f{9g9i%RYPAXD|EQ!x1Tq$dfrGR!Lp~D|-gNMCWNjQGi>h9n)2zCosx9(}k9mCM9^htJUZo%RcJXO*aDmOd(D>5Oca-T47v'
    'k;SrOm!VCET5|4(!;H-e}qm+T#rOdR>a3;Kb!m`g&G~a>jvqSWE?+|W{>@!>6x=r@E)`PdmKD58zQ+gZ;h6s$MiD_iTsz5_zG6~c'
    ';qE#Zp@7f4*!Yu7Oa&Va#^S$h|0Gi})D*N#1u#5YVedGhlKJspdvO;yjbCwf44t%3&?%ZKKx~eqYt|NK1kr~iuOhg0NiSe(FQKCD'
    '*io41_@@}~KmQ6n*((Rowg15k(OOcEW@cbOnNr;>%F^*D2()~Bp0lY<Fy`hU*0kfHMYPn$`K<;6iwrVAqk<9KKfSuOxx>m;K)@TQ'
    'ROgAMFf;MoX01LVTgC;;=c<hXTXED(6AvgW3&9X?Tr#Dx9LaDYOz(`}91iFC31wc)f0hwCVE)+Vwfshe>N&r#50BFKav!nZNg8U3'
    's9|S)P{4P`<xnA}0RYysij0<K-wHkzwc_ow;${@~x$ieSp4ly8@l3BB94i-ph_~9#(+EVqA8>l`Kv(vNo2uZ14036Ug&#+HWD^w6'
    '3NlQB7t$|gNveJV#I1)mD=@?sr404M-KT5AueU#(M&nHH{SNVt7JZ7O}VC97QYjXiPCbg2)S?7#QG-Khcg0&`?3>ceIB?8Ahul@%'
    '4XFl$2CjUs)!CTPFPF!V!U$F;BxDE#i7E-dS15npC0a@O0(qPUSzj70h;>2yVqfo?~>q)oU10*_bQVYI#{%UI#==b9C_bSj{1=_1'
    'XdlhK+Do`Of9l#$fowyRhxvGr_F#}R25MQC-xC-18kadOi)L3X&4Xl!qJs7@g73kK@KeYWKyJjjV@&xGKqzJo!7-;R2H3C4xsVIB'
    '}%)m@jbdbMVQ7{Kw_>@(k#h`w76=;`e@ZKTaIu(d-q5>`V;BBdTgeNSdFh~wIQ$nq%obov*_~J;pW)r$A*W!{zjLFuC$Q(16&n%a'
    ';SAph1llo0nATd3&cu$*u)B~wN>P{*U0=xlz_Q3}UU?*hCmfQ~}zSW^B!4QQE&kTstAZjCI!`B0<6)9-7@s28xx)W~Jw`~4#Ko6L'
    'p-e(5`R@{pWkQij~8ZeeFUkOIX1PrPQ9k8J0GZQI^3nH7A*Hj>{{lhkGRqjllT!w=S2xzjD92F3rcW^^8QGy{1nH0dE@YHmPbBdf'
    'HAX5Ti1QILNC$;%UcR1HuZ2plYOE62c5&VPh{&pBfF9|QY$|Ar$u!u&$P68AFKq))nLy;iF;KuPYl!2u3ZZ}82)Os0+E@R*Y%n2d'
    'dGZ8b8PqhJ16F^U^j4zF&TSH@T(xv7iG@uvnq7>2ExTOrFHjsfVOR8cltwGGO(K^MXtC+EriLpeN82)QCXl&*%Ss*NfxgaHNj4-J'
    'zVFtCu=ATu0l4-LV14enUR6HhDrzn?L!AvaCTcrU|MWEXlcuic>wrQqqq0E35q~GI{VzLrNW0Kq?1I-7%4P_wN0iXxbGdJizx}y!'
    'HkhbFLcC+hez*GkoEl~ltQvSh6f*sNU0?cTk|BfSIda)LAK?QQ#t3baKm%mqm_A1a`1=_1X_plep0~Z7UEeo2UO|zV;qYjBuxhLv'
    '1(0v)A%83>an68yGt0J6&paVZUR)O@bdx5mc%w>ytr>u6xGIBpT0^z#C=|}?xjTTy1LeElPpu>{3vLK$Z%=4$L0xib$yQ@IE1cUd'
    'E=+>z~ViOf;xd(4c0F(k{NO7{@afav#)>M+Mh{|9zv}WTG<`U)mq3-Ysj07{An`*P;lTBrN6=(vQ^lzvFHKToxX_^;WcdsgtzLN^'
    'XxGt7br~pOs=8oiS4P9YL`^>E<HW^h!lPNLSfOwpJ5mh1B0|Y7^?x+IkyWwVcOLpcU;8lRQw3LWS#?pxzuSoo7NpKxZh$W?HIHs@'
    '{04JEnKp?(&K<&D$0!e4Be%Pk1paeOmTC!HO;tvol1)`TJ#I3xdyH#>%u9Tv9Q8|z%-MEr<f~^Zc-=H6IFOXip7f5Vz0?bR8qs~%'
    'F7Qsk7n1ca~%q7xNLQ#~LSttf70kR5K6M<q~Qdaov0AN4A3s)U8XsdI(5P|f15eSX|q|t&5f;!>Fv<=!~62UlZLLcWu76y(U@ZYS'
    'Q0f~|Yvx;Lj!4|g^f%FEqW!0)U?LDNW6w(FAPbo}TuPU)EPd7!Ox-2uPJm?<G7obkUc&!9`S%M6Di@iW{r3Pf^-l+SQe!%*(2-R7'
    'j#SH8Kgslh&IZV0)UTJ-XwfiV*;e}V{;EC~=(4Y(ow0WiUvl#6*JOE}pl#|kGzFPX>sza<AoYdbe{ou7%kF7ocri_-9by`Z)kK64'
    'JfT_9iuMU81eM{Ew#>4MLpS|d_7k&1k&pn7freHKHh`9+>TW;uHQUjDI0R|&osLMfnn{@3Jrpc?$pv#J2ByAXSyB2-iZK6-G0<Md'
    '^QE*(@!kGmOR0f>^PlRtoih*(jXb-2MYSu<OZIg#F0^Yb!SM*tq=64r;b_xFO9l_l$`dlq;-6Hy2>%qUY*QQff&*IIv{5(GE#qJb'
    ')&$WvehMs{ZU^W*{iKi(ODZ-?wq49Eb+mF$Rr;_YT1m&gBlsd)w>f7!r{rA0o>GsaUWMpU3&tUle@$4`Ev3>6o9wYc!#LH9;1!zF'
    '2W>2sbWKVR~62X*iP)*v=JqL7USxAK7RLP088<5ThC^276JlM@}kS|jiKJKEEKufxvi;s)As5z7WzBh;JSO13KR?Fgkcm$wilv>6'
    '%JYxz(L@<ytADGJUwaNz-b>ayq5WW@F_rSZl#u}m!bcda-bl*cpPfsj;`t|^*`Ek@6b>Cy&bwBWHH3!ZyZn^RVz#rdU#s)2+v{$-'
    'B!~x6#Q@k|})@?i!0bU2_i7pDHo86qD<g*CU0Lj{<m?b6gTxv-=8-Ou(|9ucgtJ)#pXm1{b6+d3zfUE^-&QNuPFU1RRpOC;5bQ6Z'
    'A43h8z0201LNv;V-4g0IKL#Tk3OvA)g9WYyZ{Y%107l7>7N5b1C{pT$sv8ssm?I3#!R$`7ROn|C=fD2cN)7>OqQuYk^QQZjD$%8d'
    '{kt|%AZgwCRw>%K1JuqxAhHyqWzJy^qU1?Z!VC?qh+)~m8t)eq&ykcZXgNJ|g3<DN{wn&Ayf&>jTszwt7qNFs!nILr*0K4E)dS$C'
    'Vb|((*x_xP2zfGF6Sj75vnBpo>WRd{C31AYyKOx|yim(C4=qPQPE|k^+u+<36@yKiN7^Gr7V&qag7J%UBS~C;?)tY9kC}D%io_yu'
    'n)2al#QHTKdnCM{QN|a3Z4MdqD_ZoqKjvvCR6anx8v$Tatw$zF~-Zt&WRmSC{YFO~<*}m%6>zj}O?@@JS2n$88;g&q15`>hZF-b5'
    'Z05gRL!n9hGzNT{l!ANuuQ;Kq_35)m^AOHMuRZD;lZ+2U^l(D`&h`WHzKua7RsUpxi<pt0(nxY+(l@|J#(OzRhIF|9Kq)Rk`V+0%'
    'luS@Nj_U9z%uN)PRAbVqDZYW@VLlj9mB4*IwAXSYTXwZV{S-=Tb1IV1hkkIC6QyF3=rZ=KuWwj_^aTAvsGAic*HA!7k{a3UCzLDQ'
    'PLspfrz8Mne#z&RuEM`IogjI3Lo!~XfkSY5DWsC&+)fxCi7bRI1CQE67$g^Ia=%dSvi?feis@e5fF1T3NhNYix;HUspHRpy4_?;p'
    '^+%X$6j7zIh0(=;w^U*ee&;Z><9z+J`r$pQtZSu?YAD<2fm+w#EYp#!g<ZB|w(vLTY<r(zFXdP@2obqcT@Ri_sl_ZOE5x_Eerlfw'
    '%C6nQafkv%YK$7rSdUCBgOt?>$JPlT)cwLVaLfv3MH~xHm{k;Jh2nGZw)X3;AO)VAL6uF^e+(1>47h{=sMS*fOi&PQJGJ-_2)U4D'
    'rT3_h*Dk*UDi$Jw9QBfvnAjpW2nPWT|j51|f)3U)^q9e&_I7e-&q|3il^v!BFZ!=C@d`#Vo0i4yxrp(tTFJB%%>pnet`VIc`{N%-'
    'P_vnvrk6*s)zB&Hq?@rzvKbvEY6Sco3gH=Wac4aV45?z3bKv)V|%1h0qFpfBm_&vYdpgSc$L#+?b0k#k0pye&i*@YpWUb!>n5HDU'
    'mJ$li7cKm(!8^6d((^(jenrCK9q#NGp^Ftpmc?4<~2R}c)04c}Iri<gF$Hr<;7cg^IgfS7+xpDyCO!p_t3f^BzF^++UI50b)7%&q'
    '$z*ynalyI%41|xe!j`PuzN52r4Zx`Mt%TtqA9wu8c9V^|)T)-=n1r%l6HAy!-`qk5M3xr*G9npY3i%^<8h_~W^gl&JUvXY$?j4>E'
    'rwjKQa@tc$9ClfmumM~S?0xb~`!0n9&XBd^-&BKqFIPLn`X-Pkh=Ectczr82haTLk+U*^@*Wr96gng=#7>;?k{>8iwz4cOR#jV;Z'
    ';--vW(b!Jy~_h_p7j;=JNlvNJGCl=1WL_D!gaNU>Z*k=1$#eJ3cA0PDl@)%>k;m79lh|J$&|McR#Jn~G<v;y-r2LY)O&uP3pHm&V'
    'f-4f*2c|Tq3ak6jr!~JWVrg=BusMa%Tg0U_ey9UG0zcs$YlUJV&(l|Jzi^pt{WNE_2DZZs6juGcUmIsS0Barg=T3i;H&<Uc(f&mH'
    'kj6e=MBV*>vE1dI~k9qbHO<tpzFA6zc6546Jr}6O3%71!`wgmVY{n7YR5|*Js^z{7ZIC_Uv+IoL{;+dnkir`2qM8~eDZ=b$LG{hV'
    '0qMrVTBNp&)5!AdprPXWT^2G)7hO{PNc|PSKB<KPeiB!TAZ`=C9=HL3gG0dM{offaS|B46kF~cs556%a)l@Q-~7IQ^{Z)fB<tWqa'
    '&9s@*Ih>5a@%jU?`F48>C`6P)Ev%|O4BAXi-)KBNbckk{)(BOOA!N{?61atd}9mW3g66-*dz5dRgGwc@v7j%IcLHzt$%7wT6-KfY'
    '&Dsj;0D^fW3-`ud+x%TQxy>!UF{p<yOwM;#HziHp?=_~RONNUp@Ss+P`xDzCbm+N~ONHRz|P)I!?5jp2LC;^cPoP&a(GW3`)7zSb'
    'Ns}y*``fya^590QddJ)~X@jDkZ_$^-Y&vy&G<i*R=55)EhPi6`>W3djLW(1XE9~6Z&8iXl4nk0|xnH1!J2iPG;AhVu820pHpp>ed'
    '2LhS9mTlKpfs2>IX3*0}z9Eu=l7Dn%O|F5PBB&@q8{{tpMu^bWr&uM)g^@w3YrYxNj=%wQbUcu7|Y9W#JMZr8K6J)Pr?YBVIJp?R'
    'Kqzu6%Nbf`vhR<FvCw!W!@1Y`GqB)j`8Kf(*`0RBGXFA}^r)h*=3<op7L!5y|Azc+85{l#&1KAklsBij=to;GCeS7?dVBg}N6f^&'
    'I7SSu#y$Gfc>S&CRo5qL!=Tt%QG-7}NlOIxUhzu4v$SCv<NMw>S8B+BUl0&Q#sRn?B6rHDUnEsz8w-0L1UqWFY#o4D*`@i69zooh'
    'Si>&uAc~5^GjsF1!{D5HlQJMN)Fn+H}eMO4=vByEKevW9HL{<u!Ll)98%fviVF#!5PAw3n*KfbfR$P%Qr0(_hdPbFN2Y*i-5aU16'
    'Kx{Qz5_q$rq@pOC*f{_U_h<PF>3S>XBNx`NWzCRhVDZn9~{9n{@{>#k&%gp~OW{&fzev@pO=o6bM$rzrDGngRE&X5I2aR3KxS%m6'
    'LifBCJ60}}q4dV14j^Joq)XyW-'
    'Oj#zuw_s8bp<h9!L{1VJM<WZmC=d%yDZ1bjn#z*`pEXL;5X1>GDM41S97z+1A9Lt!;J6kh_g6c&pTDD*pYS_-Njv%p8SFn@7^Z?('
    'fD?x>`6h9nvos=LPw8b*+z9C3`sKr)l!{lX%S{o41%W;U9k-{Ha}Re;6H)b;uG*#s@IpQWZ_4IS3!Q>d#Fkq{oRkjbYICf+z#mwz'
    '@8~)X!p92ot{a)*gb<zVc9)pY4_hOdU$Qf0U#%p0*gCuk7cN>mg4K13DJn~CadEuaZ5JIbe$?g}qaOY1&K1PQya&C#6NL@0*s9iN'
    'e!K;z<5dy|XKGHH@j*l!IgL&yHoNtTVyr7WbaqRhPosR^MeDsyClYh@VR3l?7;sAl6p6)*dq+<@`n(A)jx`996cb##7stmAP2&Dg'
    'm)&N!FHVA9-r$~Lz0kZ_>LE_AF?0j3KbY>Jy(n9@1`)A|&v)zE1GHAyUk-'
    'JBndJORS40}dRNba(J>6#aDzJ0QHhT7Sp54_w!ik~cy|y*n)6CmkY-_P#&zZvCqPj!e!Bqu&&CLi%%)#y&-+gK&uYkY=xo3A<OWW'
    '^Ey={Z(cD3A+w5MRwyrC}i$#brIcKv8XyFJc{qp+6^iucv}ezg7Sc00Jo(Pe$6$aO1Tp4Q^D1>?gVhoEZw>vm<$Z9XJa&OQ+fpX)'
    '5xE>9i1Uh|}u?&m8I%scrids_i^T{K%BtBuE8hq>hiVomC-WiQ0595g3#h1gs)7l5b>w~dGKN_zQNq~b-YsArS>(sV-~E3r!3#gN'
    '{ab4tST%yNxTiW~Q4C=1+4DDg+Nv)!EQ82k(2fKmAcpT$E$GHo1WMRZiFhy+b?+>G(jye8*s>owx$Ue|+r2ijJdnGb^OJzaGTb0b'
    'Q5*e=fgk?D6w=A73;A9%*;`bZ~L_ZrK)sq4i)Y8I0xSFt3l?kmsaGr^X3q1tcOj$2DppiAevf22Tn_tWBj6T&c3G@^0Bx@&jGE?w'
    'JOw;r@T(DWv$&g15jb(z6>)(<IOj=teh6M@&&WQhEtfH_3&b6<uiixN026{9HTZXF2Mu2pt@!F6_`N!4b$F?-eXlZD~jWx6+=_*6'
    '&R-sA^@vsc@&$vt7e*@g8Yk=yK8JnV^rMXj8|_R*y?n0OZ38(^QJhWo)b$4HY5%LLM*^_;f6%5vbiuEu9@v)Hcn5@BV(et3K0uAU'
    'x}{WvI$WpVS8I7bW_CM>ApETGTbP1Lqpa(CK=1|yjEy6CwVnUj_M!(uM8nqy({D2BPmY2kG6>mXxm({<yy3A`xJoIo=6QSGSC{$B'
    'Zq!#W@`&3D3sLhFmAPEmmq^;4}I)+!SfXEu~ZQKrmXpo7COmYivJf~2k;ga-aT+X|a9HJ6Q>@^PCRgFlrqZEu$wI$aXV!lRk$elL'
    'CZcmQbm&1DP66A-mcCrdGHEb_HRRGGibg4+Prt23>+`=CHfPmJ=QJZV}k8m%B-vQibV<z$rnm=w0a9sy-'
    'LQ1`9<AhG9jOGV1;!JN;5o{F>VlFx7gFp+4Epl+vA%@lzP&gU`A=$Sr=qS%J(ob};;SlzRRi-gt%J-g9ECA<}F$SxCVun{BO`A7f'
    'QE`^h7M4^&uU8KZTHRQv^A5U}7I$Fl+0O!`Z3M)Ar%hgN_k94~jmjoP=9XO3++K}8@yX?=GDCgW%y>f=VFLn#gBw)7VkRrDO5B}K'
    'Gv*TjM+sxeFl|&fcsxInAp7a!jIt4>Ho5>rJPL_f_J+^u@ohBsv-R?0BI||{3!Z`IV34^Vn+{yD=ErIXrB<ajA7U?+5BZA{}YQX('
    'KS?Akh4!K6Z4Q#`kWUAg`dtoV}9o-n~y!SLn9k;}s>E>7Cv7VQQ^cs?+9U36>vyvA~;xu$Uw;uDAOWoI_K-Rv{@5Zgk?g<whuC_|'
    '<yIQ+=3jYXL+tCws2xdhz4t*UUfuafHseIT2nMyM0=EUy2BsbSnzV(&NZ#?tP=BLZzQlBp;OFl58SQ5Fo+=?9)1MQk@uE`u}YWjK'
    'LuUTi_72~)`gnl4z<fPq2cWdR*u~LD9r`1U6To$M6zPzx;lH|I&uR`_^97l^d^GIbZ{C=gk{7$2idDPXWp{7PWPUWe#s_Qy5Q!{k'
    ';wRaW+eVGQO?<k?x(y(`#m~$;^P_OjHt6RtS;jl)piPNB+%x0@D-oXQxElFcMS*_vKp&7Cwcbe3aTI*puZM>u*32R1X@iKidk9BU'
    'YH|=(<?ej4OcO8-w(k$*(*~lKfU=Qp4rci~NI+TjHwVZ>Y&F`F$!8zq03EG`D>ne{udSn)}GjDJE%Y1rN&@B4f$W`o&j7ZCa6knF'
    'vu#WhIH|4V;bfkG2c4fEoSa4Z@b$C5Oxs91#4h*Rxlbs)saMd~G(gHK(cmeFyZ_+l`5BGLGspK#c3Eh)(7{)ZWORjc69h40AQJ1K'
    'fdLtkOK9qQC6Kz)F{wzyIOab<`Qj>k$s7vu7%G%&028rm^mT%%dbtMa!i|yEMiJ8<(>&!iC>tu2pv1OzA!$@~B?WzYU=@=`e(veu'
    'Lru!5j1`EZtaZY-jl3GjA)_39DMvp$&@f4J|)pj8-TKTT6#yi2Rb+Opk*KQP4C~U8-1FJ17rOwhe&ud3MI{M<uc+ky}60^9rjXbx'
    'niUAENy-w;hk#c@4$I(%@^Bnq{W4f-<OIq>tnwbz<`R>-;26fXNE+JHjTcYK%9UHo8QYrLT52LQ8KAYD*Yt&17M|4oSIjLT>0pj6'
    '1$&sYK1<QI+4)>E;-ItQ#s@{t5tcKiMl5^h@wz!$k_|ml0su^!(UJyQG9oqq_y15086fU{a(Q9i}OE+FA<@93mvrR=t6qClQ$~%a'
    'XbzaJeqXW*<Wtrb*QV8hg*xLEEKu9ZC^EuDXcKUtwiO!+s!)+)$5q;SUNPCd6+OPyw(l%|hGYP%z9!Q4(^#NX&55<^v*<2d!))J*'
    '|KG9qz5n5z*`&x9G-82*jeb7D0UT5swO2dAcDzUny`MF)FVDK4gcD;Is$7P5umSk_VS(Q{d^^%<W!!00g^YJn){Q0mtMwfbUsMw3'
    'xB{@PWi?`4VanV3QnD+fL9L@zp_vy-fz-!c76%y)6>TYXCj~d5K*PHuB_kD7usFvfeHMZ{khcK1pMe<k1W-<uHSSEWe&{=39^OLC'
    '3%#mk{UOF;MM1N*n1dH8N#~I`HWVP6{ekq%=%O?TBbsM5xl!?U23(cs<hsMl0`QW%l(WP{h7?Ch2(rvq(!J#~DoM1|<nJS&57&!Z'
    'l<1Q@E-O!yXZ}LkJ0hxT<W`go~xVk+)=J}E5fhriAL|(cJukQ(_JH*vgSIq1b>WY2epDW)A997g?q4%5cd^XdqrnttnzuaaQ4Vgx'
    'OSO<r~EKj4pa8yPu2D8ZaG_x&k?XcviVr6Sc4Gw4_F!-IiJ9tzbtace3<BIUAOGC(yf@O>pDu?+pU2$2$7x9YDvt6y2jz-g}A}>^'
    'UXu5dv_%1wZgt*v%)q?IC0>({q-Uer)ojL23aBYd^<e#^PKo)kZyWz)(@Vt<0EA_m8WS-)0Tk|j_T~ak?W+;YX=V`MBIER7hmTlx'
    '-3&`?Twc;3lq}b*WoYll(i>wI9S!p7jQIQsc@d2-$bs?@}9^ti^iEp~}yMLvi2;bXu&8M(F)yqG?T7?3ln{>IjhXHuJ(#)r@pvsN'
    'M<I5Kle=daY=C#DCZ-{i-sBMlrGD0x30qMHL@4*G(fxUwp1~<rWbo>GC@`T|=yQqtn{uq+p(++45PuQ$IVR~=>-WryY0NkKG($;v'
    '*=0|8~RF_A6#UTusE^7TpCO!3VWJ@o^7u6jv%@ec|!BBYZ`MZDo17{oj4QE^8s@->`l*kOv@$ucb(u2V#(I**%IBO^cNzBGf#^BQ'
    'q0S}5ah8aoVR)R?j$k8lAl1Q5>{`Pld(hoR$0z(ry7B`$ON1VzEDTW|<lKw*f{hiYc2ZT{qd{APH6Y%ly05JnLh6N2Xnx+!203;a'
    '$KB04bLNu--pot=<Sc2s^e7q1%<AFaE*x<D!Ajx7f;qm1uWD1C+NO3ARL6R_IA&0)u1x+$M#TKyO(j-Adn-UxZd6AQ8`ULqtrSrL'
    '}EM}OL!5OVoN@OIJ<rGW`s^ANJ0SHItd`hHf3J6%rCJb6eo}t&0p^*W@6+D9bu9yOQLH@X82Mzn91v_Zi-!0ccL;Ps5&Syh>E7d{'
    'pf3#2s`<QS!<Eh=J-zwq|T<nKlSdJm+diYiG1>F<2ii~EHAF~(lDIWWsCyn|U&_7ee7ZTss#zwf~uRW*e7e8A1gTOw0@!7slPcM='
    'B^fVraIBD`X|N7tFW!a*sjvaP|J+mCp&p#x4V$7pikRduqAi=XljJA?bbCO5_O|c117Nm(7Fd*l-A|VLW2hxxS45BBBLc2&|kcik'
    '3B<zqQ(AVaKNB&cB`@5>7KWE}^xd{lGjkmVL|0SuvfAh_M#bwwykKvb=*Z2?miLCgFZrKJ-a>9|Hzdd_huD^jE)Xy}9k4!^<(X;O'
    '_?qAfKCGr%XamV61M;f67KD!E1*cFUVX^AtCA#0N15rQGU$T2CTU``{hS}-}o5_p?lGM*5q_xVoG=F9NglcK+HJU%l$dh3e0#BcW'
    'n6v@!9eTT9CHr#6r%uxh6e0lnz@CS1O2JudW-+WS#Fi-H2Cb)7w;}gIY1$c=Z(10UJT<b!!S%TyNvQ1!-um!@H90C27mi3(6$D}N'
    'LG{Hy7^P?sFzm`1QuOtsk6Vw;Lej<7h(?gt;V;Nk8!slqUI7JE<y&$4z0h8gJTYT#-LnDqrWN1e)$I5wvF7UBspNO6xt?c|Q(ZjN'
    'UB?}gD#+=}2B!v+=W%zX<mdf&Jfp}4#<v4kb%M%C)0BM$lT#m~)5F6+ID|-IZqKC$!2Y@etL@bW_|08;Sw5s%@=mDRIo<9M%KNCH'
    'F!o=T+9?|-XWe<&6H%WaV@mUS<GugwZagyS<&!g$$j9a9brx}l!7LRx%q9L{@STaw!91A5RZDWMo2v-UQABqgge?#^>Cq;h&h}1d'
    'w`?BY)FTvyLzJEvd{AkJPAIqNq`RD%v(Vr%s'
)
PUBLIC_ORIGINALS_SHA256 = 'b1ce4c9f47b4403e74fbcbd2570c3781d9eb35aa77c846dcbdc38ffef5a51dc2'


class MR1FrozenPlan(unittest.TestCase):
    setUp = Existing.NativeH9Plan.setUp
    preserved = Existing.NativeH9Plan.preserved

    def test_fixed_arm_reuses_original_basis_folds_and_reservation_without_rewriting_old_arms(self):
        originals = {}
        for arm in ('trend_none', 'breakout_none'):
            v = R.freeze_native_h9(self.root, arm=arm)['native_h9_version']
            p = self.root/'freeze/native_h9_inputs'/v/'MANIFEST.json'
            originals[arm] = (v, p.read_bytes())
        receipt = R.freeze_native_h9(self.root, arm='mean_reversion_none')
        version = receipt['native_h9_version']; context = R.native_h9_context(self.root, version)
        plan = context['native_h9_plan']; identity = plan['identity']
        self.assertEqual({k:identity[k]for k in MARKERS}, MARKERS)
        self.assertEqual(plan['param_id'], 'MR1')
        self.assertEqual(identity['folds'], History.folds())
        self.assertEqual(identity['timerange'], '20250601-20260228')
        self.assertEqual(identity['preheat_hours'], 240)
        self.assertEqual(identity['data_sha256'], {n:p['sha256']for n,p in R.NATIVE_H9_DATA.items()})
        self.assertFalse(plan['first_discovery_countable'])
        self.assertEqual(plan['historical_dedup'], 'UNKNOWN')
        self.assertEqual(plan['global_total_trials'], 'UNKNOWN_NOT_RESET')
        source = plan['strategy_source']
        self.assertEqual(S.digest(source.encode()), 'ecc29631c04fec517c9cf5cec4483a598c219b61fe5863004bf61fb06f4b96f1')
        tree = ast.parse(source); klass = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        attrs = {n.targets[0].id:ast.literal_eval(n.value)for n in klass.body
                 if isinstance(n, ast.Assign)and isinstance(n.targets[0], ast.Name)}
        self.assertEqual((klass.name,attrs['rsi_buy'],attrs['rsi_exit']), ('QFThinMR1',30,55))
        self.assertEqual((attrs['startup_candle_count'],attrs['minimal_roi'],attrs['stoploss']), (240,{'0':.015},-.03))
        self.assertEqual(R.freeze_native_h9(self.root,arm='mean_reversion_none')['native_h9_version'], version)
        R.preregister_native_h9(self.root, version)
        job = Loop._local_reserve(self.root, R)
        self.assertEqual(Loop._local_reserve(self.root,R), job)
        self.assertEqual((job['param_id'],job['native_h9_version']), ('MR1',version))
        self.assertEqual(len(S.jobs(self.root)),97)
        for arm,(v,raw)in originals.items():
            self.assertEqual(R.freeze_native_h9(self.root,arm=arm)['native_h9_version'],v)
            self.assertEqual((self.root/'freeze/native_h9_inputs'/v/'MANIFEST.json').read_bytes(),raw)
        self.preserved()

    def test_arbitrary_family_params_and_cross_arm_markers_cannot_enter(self):
        for arm in ('mean_reversion','MR1','mean_reversion_none_v2','BO2','',True,None,{}):
            with self.assertRaises(ValueError):R.freeze_native_h9(self.root,arm=arm)
        for kwargs in ({'family':'mean_reversion'},{'param_id':'MR2'},{'rsi_buy':25},{'timerange':'20250601-20260301'}):
            with self.assertRaises(TypeError):R.freeze_native_h9(self.root,arm='mean_reversion_none',**kwargs)
        version=R.freeze_native_h9(self.root,arm='mean_reversion_none')['native_h9_version']
        path=self.root/'freeze/native_h9_inputs'/version/'MANIFEST.json'; raw=path.read_bytes()
        for name,value in (('native_h9_arm','breakout_none'),('param_id','MR2'),
                           ('strategy_class','QFThinBO1'),('analysis_config_policy','IGNORE')):
            changed=json.loads(raw);changed['identity'][name]=value;S.atomic(path,changed)
            with self.assertRaises(ValueError):R.native_h9_context(self.root,version)
        path.write_bytes(raw);self.preserved()


class _MR1Fixture:
    scope = Existing.NativeH9Originals.scope
    config_for = Existing.NativeH9Originals.config_for
    run_worker = Existing.NativeH9Originals.run_worker
    sync_result = Existing.NativeH9Originals.sync_result
    prepare = Packaging.NativePackaging.prepare
    pack_scope = Packaging.NativePackaging.pack_scope

    def setUp(self):
        Diagnostic.BO1Originals.setUp(self)
        self.trade_count=31
        self.strategy=R._native_h9_strategy('mean_reversion_none')
        self.plan.update(strategy_source=self.strategy,param_id='MR1')
        self.plan['identity'].update(MARKERS)
        self.job.update(param_id='MR1',strategy_sha256=S.digest(self.strategy.encode()))
        self.csv_body=self.csv_body.replace('QFThinBO1','QFThinMR1')
        self.rules['costs']={'funding_rate':'UNKNOWN'};self.job['evaluation_sha256']=S.digest(self.rules)
        input_identity={'profile':Node.NATIVE_H9_PROFILE,'synthetic_only':True,**MARKERS}
        version=S.digest(input_identity);plan_id=S.digest(self.plan['identity'])
        self.job.update(native_h9_version=version,input_version=version,
                        local_plan_id=plan_id,continuing_plan_id=plan_id)
        self.context['input_version']=version
        self.plan.update(native_h9_version=version,plan_id=plan_id,continuing_plan_id=plan_id,
                         strategy_sha256=S.digest(self.strategy.encode()),binding={
            k:self.job[k]for k in ('input_version','native_h9_version','config_sha256','evaluation_sha256')})
        frozen=self.root/'freeze/native_h9_inputs'/version/'MANIFEST.json'
        S.atomic(frozen,{'schema':'qf.native.h9.frozen-input.v1','version':version,
                        'identity':input_identity,'native_h9_plan':self.plan})
        self.context['frozen_h9_manifest_ref']={'path':str(frozen.relative_to(self.root)),
                                             'sha256':S.file_hash(frozen)}
        S.atomic(self.root/'state/continuation.json',{'supply':{'version':S.VERSION,'jobs':[self.job],'last_batch':None}})
        self.signer=Packaging.CountedKey()
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        self.pub=self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'local-01-qfthin','public_key':self.pub})
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,
            'authority_ref':'synthetic only','full_package_candidates':{}})

    def fake_core(self,argv,tag,item_dir,*,on_running,auxiliary_limits):
        result=Existing.NativeH9Originals.fake_core(self,argv,tag,item_dir,on_running=on_running,
                                                   auxiliary_limits=auxiliary_limits)
        if tag not in ('lookahead','recursive'):
            path=Path(result['artifacts'][0]['path'])
            with zipfile.ZipFile(path)as z:rows=[(n,z.read(n))for n in z.namelist()]
            with zipfile.ZipFile(path,'w')as z:
                for name,raw in rows:
                    if name=='report.json':
                        report=json.loads(raw);strategy=report['strategy'].pop('QFThinP1')
                        strategy['strategy_name']='QFThinMR1';report['strategy']['QFThinMR1']=strategy
                        raw=S.canonical(report)
                    z.writestr(name.replace('QFThinP1','QFThinMR1'),raw)
            result['artifacts'][0].update(bytes=path.stat().st_size,sha256=S.file_hash(path))
            receipt=Path(item_dir)/(tag+'.execution.json');doc=S.load(receipt);doc['result']=result;S.atomic(receipt,doc)
        return result


class MR1Originals(_MR1Fixture,unittest.TestCase):
    def test_real_worker_parser_contract_seven_economic_and_two_analysis_stages(self):
        before=self.cfg.read_bytes();rc,result=self.run_worker();self.assertEqual(rc,0)
        self.assertEqual(self.cfg.read_bytes(),before)
        self.assertEqual([tag for tag,_,_ in self.calls], ['main','cost2x','wf1','wf2','wf3','wf4','wf5','lookahead','recursive'])
        base=S.load(self.item/'execution/config.json');double=S.load(self.item/'execution/config_cost2x.json')
        diag=S.load(self.item/'execution/config_analysis.json')
        self.assertEqual((base['stake_amount'],base['fee'],base['available_capital']), (200,.0005,1000))
        self.assertEqual(double['fee'],2*base['fee'])
        self.assertEqual(diag,{k:v for k,v in base.items()if k!='available_capital'})
        self.assertEqual((self.item/'execution/strategies/qfthin_mr1.py').read_text(),self.strategy)
        for tag in ('lookahead','recursive'):
            inv=S.load(self.item/(tag+'.execution.json'))['invocation']
            self.assertEqual(inv['argv'][inv['argv'].index('--strategy')+1], 'QFThinMR1')
            self.assertEqual(Path(inv['argv'][inv['argv'].index('--config')+1]).name, 'config_analysis.json')
            self.assertNotIn('--minimum-trade-amount',inv['argv'])
            self.assertNotIn('--stake-amount',inv['argv'])
        with self.scope():
            self.assertEqual(Node.validate_native_h9_result(self.root,self.job,result,self.context,Core), result)
            self.assertEqual(Gate.require_pass(self.root,result)['recursive'],'PASS')
        self.assertEqual(result['economic_evidence'],'NOT_FORMALLY_EVALUATED')
        self.assertEqual(result['historical_dedup'],'UNKNOWN');self.assertFalse(result['first_discovery_countable'])

    def test_partial_or_other_arm_marker_rebinding_refuses(self):
        for key in MARKERS:
            plan=copy.deepcopy(self.plan);plan['identity'].pop(key)
            with self.assertRaises(ValueError):Node._native_h9_parameters(plan,self.job)
        for param in ('P1','BO1','MR2'):
            with self.assertRaises(ValueError):Node._native_h9_parameters(self.plan,dict(self.job,param_id=param))
        for strategy,policy in (('QFThinP1',POLICY),('QFThinMR1',None),('QFThinMR2',POLICY)):
            with self.assertRaises(ValueError):Gate.native_h9_argv(self.root,'1','lookahead',self.config,
                '20250601-20260228',strategy=strategy,analysis_config_policy=policy)

    def test_changed_diagnostic_config_or_changed_current_loaded_object_refuses_new_result(self):
        _,result=self.run_worker();path=self.item/'execution/config_analysis.json';old=path.read_bytes()
        cfg=json.loads(old);cfg['available_capital']=1000;S.atomic(path,cfg)
        with self.scope(),self.assertRaisesRegex(ValueError,'diagnostic_config_changed'):
            Node.validate_native_h9_result(self.root,self.job,result,self.context,Core)
        path.write_bytes(old)
        with self.scope(),patch.object(R,'loaded_execution',return_value=dict(self.loaded,source_commit='9'*40)), \
             self.assertRaisesRegex(ValueError,'result_scope'):
            Node.validate_native_h9_result(self.root,self.job,result,self.context,Core)


class MR1Packaging(_MR1Fixture,unittest.TestCase):
    def test_actual_test_signature_archive_unique_receive_and_replay(self):
        from producer.contract_v1 import verify
        from executor.intake_v1 import Intake
        result,raw=self.prepare()
        with self.pack_scope():row=Pack.package(self.root,'1','MR1',signer=self.signer)
        self.assertEqual(self.signer.calls,1);self.assertEqual(row['param_id'],'MR1')
        with zipfile.ZipFile(row['zip'])as z:
            manifest=json.loads(z.read('manifest.json'));evidence=json.loads(z.read('evidence.json'))
            self.assertEqual(z.read('strategy.py'),self.strategy.encode())
        verify(manifest,self.pub)
        self.assertEqual(manifest['strategy_class'],'QFThinMR1');self.assertIs(manifest['test'],True)
        self.assertEqual(evidence['decision'],'TEST');self.assertEqual(evidence['lookahead'],'PASS')
        self.assertEqual(evidence['recursive'],'PASS');self.assertEqual(evidence['profit'],-3)
        self.assertEqual((self.item/'result.json').read_bytes(),raw)
        hub=Intake((self.root/'synthetic-hub').resolve())
        with hub.connect()as c:c.execute('INSERT INTO producers VALUES(?,?,?)',('research-01',self.pub,'synthetic-only'))
        archive=Path(row['zip']).read_bytes();first=hub.package(archive);again=hub.package(archive)
        self.assertEqual(first['status'],'VERIFIED');self.assertEqual(first['receipt_id'],again['receipt_id'])
        self.assertIs(again['duplicate'],True)
        with hub.connect()as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)
        with self.pack_scope():self.assertEqual(Pack.package(self.root,'1','MR1',signer=self.signer),row)
        self.assertEqual(self.signer.calls,1)

    def test_unknown_analysis_or_fewer_than_thirty_trades_never_signs(self):
        self.no_csv=True;_,result=self.prepare()
        with self.pack_scope(),self.assertRaisesRegex(ValueError,'analysis_not_passed'):
            Pack.package(self.root,'1','MR1',signer=self.signer)
        self.assertEqual(self.signer.calls,0)

    def test_insufficient_economic_sample_never_signs(self):
        self.trade_count=29;self.prepare()
        with self.pack_scope(),self.assertRaisesRegex(ValueError,'sample_insufficient'):
            Pack.package(self.root,'1','MR1',signer=self.signer)
        self.assertEqual(self.signer.calls,0)

    def test_mr1_queued_package_uses_shared_recovery_path_with_original_signature(self):
        self.prepare()
        with self.pack_scope():row=Pack.package(self.root,'1','MR1',signer=self.signer)
        self.assertEqual(row['package_id'],'research-01-item1-MR1-r55h9v1')
        original=(self.item/'result.json').read_bytes();archive=Path(row['zip']).read_bytes()
        S.atomic(self.root/'handoff/HANDOFF.json',{'producer_id':'research-01','public_key':self.pub})
        with patch.object(R,'loaded_execution',side_effect=AssertionError('recovery is not new execution')), \
             patch.object(R,'_native_h9_strategy',side_effect=AssertionError('original source is frozen')):
            recovered=Refresh._native_package_rows(self.root)
        self.assertEqual(len(recovered),1);self.assertEqual(recovered[0][3]['strategy_class'],'QFThinMR1')
        with self.pack_scope(),patch.object(self.signer,'sign',side_effect=AssertionError('no resign')):
            self.assertEqual(Pack.package(self.root,'1','MR1',signer=self.signer),row)
        self.assertEqual((self.item/'result.json').read_bytes(),original)
        self.assertEqual(Path(row['zip']).read_bytes(),archive)


class ExistingOriginalRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        raw=zlib.decompress(base64.b85decode(PUBLIC_ORIGINALS_B85))
        self.assertEqual(S.digest(raw),PUBLIC_ORIGINALS_SHA256)
        bundle=json.loads(raw);self.jobs=bundle['jobs'];self.before={}
        for relative,value in bundle['files'].items():
            content=value['text'].encode()if 'text'in value else base64.b64decode(value['base64'])
            path=self.root/relative
            path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content);self.before[relative]=content
        self.row_path=self.root/'outbox/research-01-item10051-BO1-r55h9v1.queued'
        self.confirmed=bundle['confirmed_package'];self.confirmed['zip']=str(self.root/'packages/research-01-item10051-BO1-r55h9v1.zip')
        self.pending=copy.deepcopy(self.confirmed)
        for key in ('receipt','receipt_ref','receipt_sha256','received_at','native_confirmation','native_send_intent_at','native_package_state'):
            self.pending.pop(key,None)
        self.pending.update(status='QUEUED',attempts=0,next_attempt_epoch=0)
        S.atomic(self.row_path,self.pending)

    def no_new_execution(self):
        from contextlib import ExitStack
        stack=ExitStack()
        for obj,name in ((R,'loaded_execution'),(R,'native_h9_context'),(R,'_native_h9_strategy'),
                         (Node,'validate_native_h9_result'),(Pack,'package')):
            stack.enter_context(patch.object(obj,name,side_effect=AssertionError('old object re-executed: '+name)))
        return stack

    def test_actual_10051_pending_signature_and_frozen_source_survive_new_loaded_code(self):
        with self.no_new_execution():rows=Refresh._native_package_rows(self.root)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][3]['strategy_class'],'QFThinBO1')
        self.assertEqual(rows[0][1]['native_h9_result_sha256'],'8cabccb4e874a1362a5dcd8f698c191246ff62ec7e2cb160aa28e4e4f575af92')
        for relative,raw in self.before.items():self.assertEqual((self.root/relative).read_bytes(),raw)

    def test_actual_old_results_signed_archive_receipts_and_N16_confirmed_row_unchanged_in_native_cycle(self):
        S.atomic(self.row_path,self.confirmed)
        S.atomic(self.root/'freeze/result_delivery.json',{'schema_version':1,'enabled':True,
            'path':'/api/research/result','compatible_reader_commit':'a'*40,'authority_ref':'inert test policy'})
        before={p:p.read_bytes()for p in self.root.rglob('*')if p.is_file()}
        page={'schema_version':1,'producer_id':'research-01','after_cursor':0,'next_cursor':0,
              'events':[],'has_more':False,'ack_cursor':0,'ack_allowed':True,'deletion_enabled':False,
              'unacknowledged_retention_days_at_least':7}
        def get(path,**kwargs):
            self.assertEqual(path,'/api/research/feedback/0/64');return S.canonical(page)
        class NeverSign:
            def sign(self,*args):raise AssertionError('old original was re-signed')
        with self.no_new_execution(),patch.object(S,'jobs',return_value=self.jobs), \
             patch.object(Refresh,'native_signed_get',side_effect=get), \
             patch.object(Delivery,'_capacity',return_value={'results':4096,'transports':8192}), \
             patch.object(Delivery,'queue',return_value={'status':'VERIFIED'})as queue:
            result=Refresh.native_cycle(self.root,signer=NeverSign(),opener_factory=lambda:None)
        self.assertEqual(result['state'],'SIGNED_CURSOR_SYNCHRONIZED')
        self.assertEqual(result['package']['state'],'WAIT_H9_ANALYSIS_ORIGINALS')
        self.assertEqual(result['package_upload']['state'],'NO_DUE_H9_PACKAGE')
        self.assertEqual(result['upload']['state'],'NO_DUE_RESULT_OUTBOX')
        self.assertEqual(queue.call_args.args[1:3],('10050','P1'))
        self.assertEqual(queue.call_args.args[3],json.loads(self.before['items/10050/result.json']))
        for path,raw in before.items():self.assertEqual(path.read_bytes(),raw)

    def test_old_original_frozen_input_or_signed_archive_tamper_still_refuses(self):
        with self.no_new_execution():self.assertEqual(len(Refresh._native_package_rows(self.root)),1)
        result=self.root/'items/10051/result.json';raw=result.read_bytes();changed=json.loads(raw)
        changed['runtime']['source_commit']='0'*40;S.atomic(result,changed)
        with self.no_new_execution(),self.assertRaisesRegex(ValueError,'original_changed'):
            Refresh._native_package_rows(self.root)
        result.write_bytes(raw)
        archive=self.root/'packages/research-01-item10051-BO1-r55h9v1.zip';archive.write_bytes(archive.read_bytes()+b'!')
        with self.no_new_execution(),self.assertRaises(ValueError):Refresh._native_package_rows(self.root)


if __name__=='__main__':unittest.main()
