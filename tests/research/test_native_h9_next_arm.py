"""Frozen original10050 compatibility and finite next-arm counterexamples.

The compact fixture contains ONLY six public small JSON/strategy originals,
exported by Main (10050 custody509e597f...), never keys, market rows or logs.
All new input rows/queues below are inert synthetic fixtures, not research.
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
import zlib

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO/'tests'),str(REPO/'core/producer'),str(REPO/'producer'),str(REPO/'core/runner'),str(REPO)]
import analysis_gate_v1 as Gate
import historical_research_v1 as History
import loop as Loop
import refresh_hub_status as Refresh
import research_item as Core
import supply_core as S
from qf.research import runtime_context_v1 as R
import test_r55_native_h9_node_analysis as Existing

LEGACY_VERSION='d461d18bb90860ae658ce20c1436b659540a151e87fb00086949815c133340b3'
LEGACY_BUNDLE_B85='c-rlJ*^=VemgT?XYqgb00wR+(%LgV2;Yb9a0qLa-Bu6uFlR-#j{qMc@K4S9l$jEDT<JPt6e(>;cG@Y}DwbvfRfBs_hOkEu<t$$CC``s`9`<M4>vR|)EY15i?R>~p{HFfJ1`PtX-Q|VuDya?S+wst$aRcnIdb~4)?6HmEb0>#Pn^dJR0C!Y=`=|+*ujpj)HQvVW;C$hgR6TeWCpvY5iwaEQ}{sn&@1I0e-ct)r>RfxY=EpzW#x@;!;7d@SqhN3IRu%G#wr<kcxn{`k2(q8FXeqmZ(<<(JT)VAamBiSqTtFPIzIn+zT3QDiG+c>|RX-@7HMrrb~UV`;i-YVQ~6u-c_rIjMb?`roHV2{S2#2VGsO6eB<&dfu6j{R;oD<heuy`#RvzUA)4FZ|kHEw-DYdwwsRY9n{6O)ISRbYI@?A8Pr@hde!3E(5uH+9->IU*xZQ-%T!Ii|!psW>O~4*Q{Fo%SOx7cgRrBCw)imnzsDg)y!mTC7Y_FE{ugOt5&|)+S2u_GnjPo>>^w(<e+e{mcy@lVIDUvlb?ChgQsAx+BFyYTU4P-I`Cs}H#vBUD*5g_nc?rv*d$#ZHoHY0?C`hRt=HP9g4~l?qD#ItSB!cNeR%X)%dF=eFYU)h;iP6AD6^rHd9@+=Y1Z}>UG@~aGAvIv3-4-JYL4fWvtf2M-T8H9d8KE~Yd!f^{@yD7zWm+%4E?>x{h`;+WwSfvLDAjfr}d)W*5a^nof<ZN3dSbx(}i98hYx$d=~OXmuZ_Q@wJYaAYY}f&{cWIik89WL;CQld;{IG-Y#nDYTuI?_Y0r}_WDVPq{MAJ9+>&Hg8ADw*hF)nbCHg;XTd!sV9rBmspg8_ye~L51)!U{!l8rQvy%ajPO!$V^o>_k4TM=|NZ<&g%_$hQdG!sL!JLb^1ngx8!>dDYCu60tw$~v>5-k$x-`V;IijqvxAp4D!-QLYECl|dI1)g7rrN9{V!$lNaE$z&n?r}W&s5;|SzQ`xZ=>imo2m?MYuwCh*C8|RSucCB^gU`Nl=CE6#i&-E*;FQ@AbH)?EPk;8`$;W!ieE!28V`)6Hu&)CE6RZolDv+V0^7}S2Dmov-g;HUC6y=~NiWE6yN@FDh_pf;>9BVU8=q}k9e%|eZhp)HvT?o-%TFEtde4p>j2d(9!cCqJIVrsX7N>g0wy0m3c{vw*&blf+Q$7M|1bhgoS_c|5c7#7ou8EJo15sD{0?2wyz~_5cj_Q#GY^0H<5}PJ$g$3>oo0NtP>?CHV-+Qo61O^2c~`UhmAyCgE6<yu+^9hSHI2rX$GySw;@l;}izjW(|~aM^}SlKn)xn#)XmUEwAtktV=dvmwvH844EXpt72bH;iYrQqy4#y0<xC<w4X!Ptgr8`wZYYCai}*+Tj+0>!@tP}jE-UHwNb&|l{hw1TOk`T>o7BF$a<(IkWV~=Kl!PSzfF9OW7eXWY0$5$#wK*<xoYm!G5MWj3^VweU7J8zLmSoD6Z{YIt=LXgXB3O|!G>*VVNWe}KXn;LK9wW<xHN`=jBB59yfRW?F>u)*MjhBq8yF57wPnwWI(S|JoyPt!&W#jyUwbX1m=yldyTXoR*g@M&?aCjHBtz5XnQPPWSl`LC#teQEuapNKv0tP;JiCXz=_md_evC9C`^<dTJbEj#h5WL~U*Zj7w+Xv85nISEW8l{$n`tIu%px{5y*7t_ZXnLjT<D?B5Nim>qRK2x_}QF3Z^08vU>N)X{-by;iZ?#&4>p+J*Os)e24k{w_OW)~K@4&`z#8C)N^v4Y449Me+}8I6zLU({k>aJJt7k1T&$a8BHHR%ichId->k^LDGk1|fcD3nxif5^*3Cx8ZcChahu@|@+z}JE2no)X{&R8CdfvK%Y4nI2t<Hh#bzBq<jy_P{X?_&SM1$=M<ZiM)2Wx&8uO>**F!t6P02!2}35xe0BIM*cK0*^9XKQ)Jo3_gD~E5^Baz0w&col$gQI~yL@&NxPoC;3`)V#s5^X*ref(>Y;viC9~#fitu|JGJGN)ag5;++8?bedct9-Hsd!cIz5T{f5y6;>3yKo1UtB{mz9Z@ump#C%Zvh8ok&J`Rt}prS;0sS4z|YZ#sHz<Dakm6>+qKwS^yKsKb^Q;4Q#ccMkaj2dzHht0B)c{7W&~okN}>=?geF$2y`KJO;iTrr@36qtM+j=or|CkL!i*9K`*r3?De)xi8NI{&Y-D&0r&?z}OsE6=$%~wlU0e;5;zc0T$!l(2a+fV8SMh)Wh=w_%YcTY$)w@%#_Zt+bqkwz4+j4=7Di4nPevX6+YU=TH)i7VrXg(zil%o(+Kb34XG#3EZ~kdx|-l;vtd{e*QWEaPQ-h{SKtsh9eka++N<3E3D4xX0{)|gc{pI5#=a6FCWpWbXX~~4@=9rrtKD?1sg<wTgwL=W@Qp&<`S2y5c&^iJK|jQia*o4ej^!<J9&;Gt4LgDF8TmvW<jrSGVNZ}X^y-jZWddV+<O84F7rGlu6vHmzYLepFShL4A>KEOk4-SfR<;@Pbk`jjt4_JQ*+u5_dC^&!FMf~oZ{gr;9ID}YMc}l!p1K&5xPWjHh^c*8I;NPg_Sw7-SKPE2WYmg_!6m5Yxu3ya*@qgF@PUPS#Hh6BYgBT@&zXPvyvi}79yyF$XW~-n2sgZ0~qyxkk^4pzrfPaDuUt{3)fw&mOeQ*l+$_V$HBRcmpBQ<fof%|y1pT-68eb{*ATX70ofIk7dfPq*OVhC&;I0=rL`326i?3Vu;A97#q!f$<&!`5FRF0~wR^X~bHGZ*XCMBw$xOgC(sc_ZUR>=lGhhXQ)4nM;Fnd(4*?7wDIMS8ErXvZCC}nJuNxS4Zk>t*mRW<cVra4&&fj%V7^)oNH2kg!O?V44$uP)4C77<{$><(z~!55f`60A3pm|Jon{Iu@EwbuldW)-vWj932xzzI*22X;|TgQfCr<>gWQ=1Y96pLgl!?#SawYe$cN6M$J|4FgzOUFed=2Qa%P|ORTvt0Q34yv9DCWULGYmY30(H%?;HuX3oh}rhM&T3zQ2YIY<~Upd|Y$&$!^^_a+n_MRWE6ekPZG0VC#|W;h1mfZQnIukKlj>avOI7?t=9WJ=rMcz@mNvj+@hQZ^`^Bhs+^&`<AyU({xlm^99OtHbq`gPO_q0L;*h_-QRpL-Cqg&;C~77U2v2|Og>;jKiKh=IJA*2aLnlV;4#o4c&Hy6F5=D*|HFEy>fyP>aWljV%BTA&uVF<ws`Cj?nn14^_&MUsum}In5mUT+rcrJlfdfI_^+;m=!JOAjOz6U^DV~D+gU|C?Q>=NIDF&TmMOX36ho7w!_<w<XS;W;C-0rZ^)MP^#tf(b0Dc(R9hK2hL+JuQ2`5%1q*+=i6ty*Ecp_;_&HIz41?@qU*JeTqWQPThxf=>eHFB|2Ays%rs7OsMO<b<s?<y>SRfx?^uxCp#-y1<JCVR*7px_{i(LHq%GqgZj~SOHAl+_*?Ffeol<#H{3&8)B_{#$57!tk<nR;Yc}S{U2+t6Q~C~lehqIKz+ff=Glz(KYfpdlXE`J@zri>4zTf@b7{U8u<`;uat#R261A6BKgT%|@Fx?oaMbX_$&u=XgpqCwGIL=YS~p|f*P`4nPi@+Jc0CYZ-a0H3*yahoqn^MU&#Z5(XUesJ+c6V)HTj>Ytvqt?@9@MiIKa*JfZ^ck9ABAt5ieb`E%Ev}*Hq+-PqnY)sa8h!afusVkHB!Q^I(0F&;`~xp3qvZl;^X)*iQRhAy<mukV}60mE^+fTd@uhgE&u^SyD$`0lh8xpjvs?T-c^Qw>uMCl9Fa^q=!eXjc^3K4)|Dt=U%6l_&+d?eUWl0=>O*bpI%4jHrHLjX|BYb;HxF&SEMU&>#bkp63G~GZ3cd>*;#kJuo35MXSf`xv!!F2HyKmi<_GmGnSGaS5o^)%?8bdRy^hblT{pu2fxF{l0)OEeO33!_v#j;3^VQ0n?INFibu(wSl4Nx*#eFNwElcDOxQ1$hpXQp6oWUAF79*1Ri$8vT9iMx<uA=L<%j?h9@fFYet2*X$#dXA!{wX>pS^iZWH|IXrIw#%L^1+)#ZTrEm?96fJ_I0utsrJ(DLeKbI?P^PBLiyqdYaLp$uiAM=GCk9?LvTRkqZjP+$heRr_B!3!+*wQ<*vxX6Z$(XKq1sfVO-IRprOpS=pHN+%;(t(_xTXnPAPkZ`=QS1s!@;femRa`;WFVCL5a+4<VF*58w|#H{aNd^3H3}TlY^sUlGjJyGVsNRpkp?wB0~5gWt+?R)8~l{(zO9_{52{bVj?I@GbEcU&<%v{N@ahP>8acj;*gy1I;QAHSZz->$S|4(*7U{^;hz}Vp@RZtgb;(l}sW}Wv@JPr*P0i$I<m><BT(#A&Ho%pQhyhD*U+{X^o8!ZOu^x%Jr@e4Ya8HkYvB4zRIQ#ls*gw@7I=9a<sv~-}4bBxv&~@n#!Lv2Hp1Bj~-fR2F$Bd!TG79VkJdX54bpvEX#61ha?{siMsyU2g6W54-$RpQ-?Nx!+ty%8bLWO-BmfQ!{bnKPXomndTMNPg8Jlnm$*dy%FQpqL@;^45Yj!$cA`Y+(cZ4db(bbXy^RI7q~t)QZMo}uWl$we}A=M~PyF|4_u-;?}XdxXCfCfmSjFbVX$Ol;fVBEOkfNgsC8{o=dr2>aU6-U0>qmh>NMUiS9j(r2IRfKH~X<acuZ&X_^99QhDba*F#PgOn9xnVnZ!C)i}b$0Aq2T_S%6-n8t4kJu5#>wx+_MG)Edb!NnY&cQf~h(A$3OdrH#<JlDPV8fq_eY{zRV3YJBeE=Ths=!kfysvlBHTWImyV1HWT{Ei<yqxpQq>S(x*4YO~zILXA{&`dNp$Fvey#CJZem1S|_WVi9h`jLxysj4^Pd$dNeAcmNT^mJ|UwewP-zZmbFrAK{xev9QM{mfh-j;p%-8@>ajEHhneM~m9xIHI%U-ku;UUo^2l0G((uXK<@7)Sgcd%<U#8H0Bn!11C@@f+5a?=}<<$6>y9!+kiwx^o|xm-BP&;pj^vgTez3{AxwVXPJDpbP0Q>eh=`1a_Y%tZArxSuI93gu>K47bqQKVcWU*{@Qsr6NcKW@gZu)1Dv>VpU`6qLkx#)9IS+Qj4%Q60L8gQL<e}I6eqBI(UQ_F*^G1|+FLoRov6m}&{WZq(BiJW&k)N@rJz~uL8Be;OSUKWH=J)54vxVO+Z7Kh1CB3dbG;ilHZ}j>8cJy`G+aYJ&t+Y0dkxtb!<@}r0MAC;+wBVkVbG!CcPD|W(eB2p>;EO&a*^K0^b3N02pf3rWocg*o-ABmoz6PpKRpHnv!J}alizB#jD!4YS6~3h2?n5|e=0VHcB7Pr%74W%`@;Ausiaa0ZtJEJBvf^tr$T;bjc)rYef&*SsEVyrsebsMc6M2ybJK*^N5hJX9w4m5%i{2R7#64c(n2%T*4l?Yc{c_&y_DufibInA^*4a#yhuuwN39|lpT=czhjP`WGx)AT%-PxdwU`Kxo$zE;I=Y3mtPVoEl+aPabD1LZ-O+U}ALiYVYxn9C53`y=Ej;9;O<uIHUPHVG_YqGz_2e8+Jj2x&dbZ#G}g`8tO`#0xhkCo5)Nc-j9jBP@<neTeA>uwpkSFU&Zi2Ia713Qr~&G)dUqYwOfzJ8WG+dc9=jkvYS^1?CXM5gq%?47>8p7-Tuw~gK(`doI7u$#@>^JmU+=eu$Yz7Bty?^es+zv-VHZ;@UC9M7Uj0-S%9p#pr9@oaJZuy>dadOKh6%B{duA$#M$DmRgH!_N_C1~IVmT1;PT%>JT}c>S8#GcX-|+G9RWxCfhW%@6uO`nQ+!?s)O74NZ&d#gmWw&+JOX6xv()r*;QD6^K)>w%+nDo3V2u+tY{b$QWcteGoFvuW%jW9?28FufD7ed#8Hd`BhJl>yGpEbWK=JJY%O8)1pIphyva3XUonlh7)F$;c9*k1*cY^r&`oE_6fMH!rVfeB*;bEW(q&Bz}twIrhV>5f%__^mC5F?9~+i^rJgd?sgbYZ{7jlz(baT~D|lQ@H9Di3bO+JzzyI>TehK!wZ4x~VFa4khRVH51rJ)c~E)lk?pYt%nfs0uyO6u~O5*Y?VZl<tcGSLXrFM;b_s942BciDvyocz78FE3<P5e=B2>i!fWJ5@we{nlLdi*5x2!M?itjb<|OZ<@ci^%nr<6D2aDP(p)2FXtqymQ!s+;qr>aMgm}8rqypB_e+6Aq9%mDGLaZf(zV*90v-ZH8)O8@DgrPU3da+W`iV>p==-qB?Xz4oU3^NK(@`m!Euz3e#2jEmL`@XoT9b?%A9}m2<t_qD?^b-G^FZW5Vg!k=dFX<Y5Ug#bJQvT7&5)DBMcsGJ+=H~=8#rDomOd0S0i<k0OCl5&_Rb0ZeNYM@LJ9fKXqq<w1tm5ik3RrHV(4nO=mae1!$vQz*pCwj$t2{)$qup}H^U#R{y`L&0Ge7p58Vk8euMV2566pgmaq;^w}f-*HiWs}w_zXUREec<+^^|807$uBc4*)TLEi+}U{6a5kp087g(PMtcbmlP|AE3LHHOFz8oR=853;3wKMzS^uLrDs8*s6b?T8y}yw>DCymh7~k<jadFojwS!oQFRYp4Op%|C98{R<UUDG}7vKZpPV=#kuXnqfjNc6>|}@6E<(3xH3)%89;xxhHo@PJ<->l7(2@SB4&{+u$llW%b!!2p?cWjGYK{ZwMs&Kawcft@Ho*?};cJ?w8-9^+t)0UW>~}qTNNvDyRXhTaE>NX{_hvoXHm2<}&6Dl?frHRrl&A+(KrlPFt`V9D{UnNDgZ?_mE!oz9QuA)B(JjyyEX~-EfPHX=yN~k<$D4#ft}1tCd=%#*)WLa2|P5p0P#kOqOY*)$L0psG6w4-sT{h#!bnI$6eF+@nU-$tGihZd%we$ZeZ_hHMhtFPh{i@nh|H9c)A`nrM(8J!*O1+obw|g@tMjodM*%^WZhf~6wjKd09$eTvIq3{sD)e*Qun?H9mr*a^hi5Gil+69T64qRWj$U<!Publ1ad!6`b=ZHQ=->eb|Jd8UGa$3`8IAyqb}@m%iH)4>_CBsXbvL^N26?F&nwYZoi!*x<=8+u9cVmKM1kkBZu>*@1f~4>QM&NSpHfO|d!;E_EEU<u&93nKn-)I#9ng`-lm$~EJAy429bW5wl)2!t2d|yV#<*`CVBKr{A5oXmWuyZpu_T!zrb{CvJZ5}Ds{?%P*o@uYMnx`&_-7g$pfUxILoK;%cnAtYYGwu-*a)S*`;EdSLo4K{Y0gRR7DruC9;b-3#(p8M3;8S7QZZBdVT<fhx`3Ww@6l(>^^W>$w?W)bMpti0Eqte&K+eo8#HeO|;i%1RJKi&oD9{+SU>Cj|j-85phJ2XV6=8%w=EwmQo(n%=eP+xAZ}!FL&Z9Dj`qaJ<W%ci|@F&!VPt5nfKO_1d=luP62lP^UL*A26ZSWnSfN%+827Mz39W*_D3k$LI${CKXvvgj;2+KEmhXB7JD04vh6F>*bt~fN&yiU?f0@o)>aM&b$%8d~usDB`wn`zM?o>}rdT7t^y;|Jg(=j6|uxfB>w9}X1a*gTroql=M+gEu(zaK1;*HfbTCP|c;r`6UZ_Fd5DAYw+}Zt~ox|+RWf4{a?jB@Y!PqDI<_T*hSdpnkVmNF+2pTu_{wfVd^&T1<2QcL#GH*!AiUReo}Og<xA_Nd^-193!2lp^;x3Nz~?*HJlD~9O>B_go-5|+h+d0%kcg?sV@=UoVftO`Lz+?Pwe>O2hadGJ_s>qCiznor=PCEoJp8|hAA@Qna9Wd%8dRnVYN?!6{S(oAoqH;ys<~GbYQIHdZWQMXq-r+k?TvIEZQPt{+X#Nyue7GuIi4QUKTrD3J!)gw+t0Kp3gE;dfc61i45X2_?2GwIjfjVn={%n-9qu}ZjpMot&)S0`F;GK>459@BEPx8vM1quvdj(aW)|Ur~sDZ51>w}Wf4BfIX^E(Mo&+y@dJX<L<#mlMob9;xRsR2ZSiqrfP(u$;addMM&h_>Uo^lk(8B5Lm6tJ{Bk7Vbm+8^|>;^zmZvQ+->^>u{ZQ17fCYG^1uxJt;y8cYJ;}5rmLP$F7+hqdGhJCD-V&PpTV_o%34hTtcON;dc_MGJ-8BRDTaz)Gv<V$N3kc_3T>!t;SEEW`~~ruHV5mJeQ4ghU~X1hid7k+q)bjcgXzOr0V2fuwzvaJ?9!scRn!34_2y~;`}lkoAA}!eLDb9``J%mGydg8ANMu%PLT7{vmm!ZP1o?hM&{4=xz}}&N)h&@EF<<e_M7wUj#0Ev$g$-dY5vl4&3%JYG>6AQ8yKgo-BC1M%FXfq8Mc_e*e`SgVj<p{fbGr;=LlS!F*$b2BiReC``bp*BX2b)pJ2?;BU&@k0kL*^_vB1-S+v#$|Ak!gE|HN^^Z<L`?NvU>0GLUn+~3~%H7h}!tFU;HMQPNJp1fHb*AM#=bJGKs$@gpZLtp^mh#PTT+^GA&wMkAsjD1(4gwfRchsWqX!>(N~2*$PO=cqE$Yf2`_Cy(&2SBwy{0a=bOf~ZY$Z)M)>6T}Yb;Ft(UNPbH7W!Q*A2@0OW?-`IEk!{4jVn=Vo21ADtWEdTE>c0&7_jf$VA0exX?xzo;Cf@eiQ_Hv_#__s9xWxLJ84I4j93LN;1KZmW9=VGqDIikN-{?8dOhouyHNWfTx77TWsdRC-(W1eIRsZ1|`9xi2&d?cfE&L4pk*MFnJtETaSgeU`5Ar=vVb8e!=v&8VDLJYwt`j8pb}si=K;p<>#*0f6`-RPDT{#?pR3`Gx7Jt=8Cw1ZUfX(fQ(%z}tE$+`*{+;W3_DMlfsg|Bo{JAAO`p|flJLDqB>WjaCkb`{RWzU@FUT%3j!_S#0uFM19`*~g$yoQJ?;!BLUdY3z5D)mO`{ja02-zM>T?h!5fPl>qAv62!8D!J;~Qv#^r`S1z+4Wj9M*#F1)%j=^$_KEI62@>1r2pmQJboTWn{xt6Z{YpJk=rRt6`$)WFNV>2i#O{-b-K3vz&+%HssU~()U-u<`i$3hQ4;jgjq5g<@xF-@5@Xd+LrN@MLNCscDBhhb`1!i#EnsgAiO18CO+@?4W8!4&h2)zL}5zhvQxh*OOnbIe*>ksI<<WjBn4Q^7Rzum0(Js9pq)A1&ee&QaBIM^+2-04;Z0)JQ#xsRG6!To%Ghw~|MB5wACyZpXjGv6cK=d%^WOZn-ZG%xzSYlxRnv4L=HI6A-DEc-=9?<j%;w-6V=VazSKZpIirw0So1aX#eN#0=r{4d2$(EaXHTG8?}n(A4K9eEd~lGV7gm5Cf|ZVPT&{{AE2~Lzia0{0E2n5YK##XS%q^6e!XMenI@@8ovwMe(`nen`Z;q7Bsa(GZLYaOY1@ZHk*!ETt=dwv#6irgm_<=I3VA*1m>P@oZ)8k6dR~iNgResgirDU|Ds%pN~YbTm=B`lANpfmtNGN5etbS+4!0=yeDCRe^8c&sH+;mcCPm|GPw)3q6531N!I!3@F!#vIo_e7iCvMzjApEo`mml@!oeuar<#&JZxrJGVH{QY5_H)lYk{nL-4n5+Hz}C6+Mn6bQU-MCVAE_luy<B*5xoj%l4Nd<0v9rPRr*+W#ylraP$o!u9$L|72{y&})o^ne<6m>uO&ID)s^xpPu=8ZTNy(gT}T-0>=%$cAA_$~P$_S#^Lm~Wx{<3-lr<d{M>u#<zIG&$9sClcRm)~<BwkZc(EH2uKWXlCe1PKfK|JN-)_Y8A1_8&79&^YgSt@7n)HGRcYOLH-?FzlX0K-V4qh6P{0CIW0u{h%ouHy1<{-19a$@i(UDKa}l18rP(d<UM?T+Kjp6{_K%?IUFjXg*`UwwmID)bwiO%{KO=dXw4Z7~qnc-z7$>MzF+of-y2g<Fo8Cd`Q4Qc~B;sDeK3@1Q@nPvvM+gqk!$+S%ESxLm;5+xIN4Q5!9K7^I!Ikh?w8ykjB<5ZFTmbgLJ;|@$#5-VrQr~InMc?L~Tu2kewrg<zeShbN?+d%<?_6k$cHaIUQ&SM{iu1fTaRJEu)D-iZCJJNAUy3`g@qpT|TqlTLzB_>TaySHoE`P7W(+uJhZqhm5i3K}qc$5)+PlKl%$yU=~+&n`R-#^BI<B#H?;ZiLsI{qmBiSxYUORNWeZz!*7_=d5(`zdgnz8|6AT2pHeoWvJ%!c?C;Y<7K_8XSyQ_jjO4?)f<^y3hDjzH`wU*yO&>;{hLm$tTIbVUTz?_$hav4B*F?Q0j2gYBMM!&h@p!#X~$}9>lR)w4s~l&~-nrJ~Eh4{FgV}C{ok4h+TiBK9LZvv909Y{2j4{@##K~@14PIlcx0zdz}ymIg59~)B@ZUajQ+Uq0F^j=U;n!p4%M7GUW0Yv4FhzbIP5m9ZkFqJQc?>ePmpx^<+Fxc;>g6$?0r))MK?sAMdkES7RVmMm`5-?Ik1KgMS|p$LTlu%n323PtClefBRkvdVf`sWpG!Te?LBde+=-iO^rft6=sC{AGo;Oyu0;X4o+=glkY>kU(8}tGjl`ptm-TOe!kb!_)0}hMym0NIp|x?%-9qA#J}M)@PXISgr=53@ep=LK7zQ#wWA~Pq3P<@$Os~~J1sBBS48X+%@xR9y2S%<D&qT(wNhTgjf+R^qIu_>;%nL5=ga@ZIs@VN?YvuKkMUR3WfFU+la0;|!d_96!Dlu%AB8<VV_1iDT$3L?>URQ{R;~LpKY4e?!;j80^Ry@W&YAo9ju=}CfDcdp`dO{+wMN(IJcNJT=3=S2PrmroGD>|AfoqVwdbOcNkNViSc@JVNuAfzp`ZW9>Hfm5!I`USI1ii%~|GL6{Gx2>oRNr&x{q?SBj6ZrDJan)YbH4O$I&r$}sWvEj6yL42>FwLB_!A!%??=<S@k{DmJoh0o#<P&{oJU>EOCa#_^S+Z9sW_hgSfAdb>fa9)5*<C!fBFjmgXl0Kz!e7n9fGVrx}%)L?D`=0ccb4kQG%oJM#c?^T4rAc|Ip$8wkT4loV?r|atAPq=p`7B2{{eHwmD%3I8nl$`Yr;P#$-wW3cv^J*qc`GR%j(a<7Of?>inKakiA_NHC@(=n3us?+>mFQu(o<5z!1THQgJsJ3C;cG01yY?&3EhZ{5<%{gZ~5Ah#no91oA1UFFQ|m0n)<B$2@u-(jWY#fq(mLP*5Uk*1D={4jC=L>1~u-kNe+s{U^izhS1;mc?Jrf4*~!|AdXRT#V=*k8gOhR2F(Y5b<n>lZam3}UM4tk@?GAKQISm!xXIGV#Do%mfdrjP&Ca*KZ^$3=`OdKPnv)g^gxxBr{*lAd`?r7YfPeO*=du0%J<mfzd8Fdsdgs*PP}amWN_NII@g|85gC7lC&l?$h`(nlI<@cX3r2aj*+h-!DZWaHzE|Nc$9iHb!A72hYLP0My<>LBY`G&Pl6fUw<uS4piw;v7m52AfDT<;XH?@KUtj-mlgSikrwFGCFeWrzCzioAaR{g?mqe*x+bu~G'


class FrozenLegacyCompatibility(unittest.TestCase):
    def test_default_real10050_version_plan_strategy_and_manifest_bytes_stay_equal(self):
        bundle=json.loads(zlib.decompress(base64.b85decode(LEGACY_BUNDLE_B85)))
        raw={n:base64.b64decode(v)for n,v in bundle.items()}
        self.assertEqual(S.digest(raw['MANIFEST.json']),'eb8772a645b60db4bbd6041ab16b1419a25428d9069d96873e8e36484cfd7f5c')
        self.assertEqual(S.digest(raw['original_config.json']),'4ea51873fb0939932db83742b01611d197317d85d8448506aa0547debe1b36c7')
        self.assertEqual(S.digest(raw['original_rules.json']),'a55b65e1bc34f6c142b3e7169d9059a99bb1d6a4aa3e87700cec354f1c85d637')
        manifest=json.loads(raw['MANIFEST.json']);old=manifest['native_h9_plan']
        with tempfile.TemporaryDirectory()as folder:
            root=Path(folder);(root/'config').mkdir();(root/'freeze').mkdir()
            (root/'config/qfthin_bt.json').write_bytes(raw['original_config.json'])
            (root/'freeze/rules.json').write_bytes(raw['original_rules.json'])
            identity,_,_=R._native_h9_basis(root)
        self.assertEqual(S.digest(identity),LEGACY_VERSION);self.assertEqual(identity,manifest['identity'])
        cfg_path=Path('/qf/runtime/freeze/native_h9_inputs')/LEGACY_VERSION/'config.json'
        context={'input_version':LEGACY_VERSION,'native_h9_version':LEGACY_VERSION,
                 'config_path':cfg_path,'config':json.loads(raw['config.json']),
                 'rules':json.loads(raw['rules.json']),'data_sha256':old['identity']['data_sha256']}
        actual_hash=S.file_hash
        with patch.object(R,'public_input_pin',return_value=old['identity']['public_market_metadata_sha256']), \
             patch.object(S,'file_hash',side_effect=lambda p:S.digest(raw['config.json'])if Path(p)==cfg_path else actual_hash(p)):
            plan=R._native_h9_plan(Path('/qf/runtime'),context)
        self.assertEqual(S.canonical(plan),S.canonical(old));self.assertEqual(plan['strategy_source'].encode(),raw['strategy.py'])
        self.assertEqual(R._native_h9_strategy('trend_none').encode(),raw['strategy.py'])
        self.assertEqual(manifest['identity'],identity)
        self.assertEqual(S.canonical(dict(manifest,native_h9_plan=plan))+b'\n',raw['MANIFEST.json'])
        # Reading an original remains a read even after the installed runner
        # changes. Its historical source ref is not new execution authority.
        context['manifest']=manifest
        with patch.object(R,'public_input_pin',return_value=old['identity']['public_market_metadata_sha256']), \
             patch.object(S,'file_hash',side_effect=lambda p:S.digest(raw['config.json'])if Path(p)==cfg_path else actual_hash(p)):
            self.assertEqual(S.canonical(R._native_h9_plan(Path('/qf/runtime'),context)),S.canonical(old))
            with self.assertRaisesRegex(ValueError,'existing_plan_not_new_execution'):
                R._native_h9_plan(Path('/qf/runtime'),context,new_execution=True)
            changed=copy.deepcopy(context);changed['manifest']['native_h9_plan']['budget']['source_ref']['sha256']='f'*64
            with self.assertRaisesRegex(ValueError,'frozen_runner_source_ref'):
                R._native_h9_plan(Path('/qf/runtime'),changed)


class NextArmPlan(unittest.TestCase):
    def setUp(self):
        self.f=Existing.NativeH9Plan('test_freeze_is_inactive_and_byte_preserving');self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.root=self.f.root

    def test_new_arm_is_independent_inactive_and_does_not_mutate_old_frozen_bytes(self):
        old=R.freeze_native_h9(self.root);old_version=old['native_h9_version']
        directory=self.root/'freeze/native_h9_inputs'/old_version
        pins={str(p.relative_to(directory)):p.read_bytes()for p in directory.rglob('*')if p.is_file()}
        before=copy.deepcopy(S.state_locked(self.root));new=R.freeze_native_h9(self.root,arm='breakout_none')
        self.assertEqual(S.state_locked(self.root),before);self.assertNotEqual(new['native_h9_version'],old_version)
        context=R.native_h9_context(self.root,new['native_h9_version']);plan=context['native_h9_plan']
        self.assertEqual(plan['budget']['source_ref']['sha256'],S.file_hash(Path(Core.__file__)))
        actual_plan=R._native_h9_plan
        def read_only(root,context,**kwargs):
            self.assertFalse(kwargs.get('new_execution',False),'existing version was rebound to new execution')
            return actual_plan(root,context,**kwargs)
        with patch.object(R,'_native_h9_plan',side_effect=read_only):
            self.assertEqual(R.freeze_native_h9(self.root,arm='breakout_none'),new)
        self.assertEqual(plan['param_id'],'BO1');self.assertNotEqual(plan['plan_id'],old['plan_id'])
        fields={'native_h9_arm':'breakout_none','analysis_config_policy':'FT10_DIAGNOSTIC_NO_AVAILABLE_CAPITAL_V1','param_id':'BO1','strategy_class':'QFThinBO1'}
        for k,v in fields.items():
            self.assertEqual(plan['identity'][k],v);self.assertEqual(context['manifest']['identity'][k],v)
            self.assertNotIn(k,R.native_h9_context(self.root,old_version)['native_h9_plan']['identity'])
        old_context=R.native_h9_context(self.root,old_version)
        self.assertEqual(R.execution_config(context['config']),R.execution_config(old_context['config']))
        self.assertEqual(context['data_sha256'],old_context['data_sha256'])
        self.assertEqual({str(p.relative_to(directory)):p.read_bytes()for p in directory.rglob('*')if p.is_file()},pins)
        self.f.preserved()

    def test_bo1_reserves_once_in_original_queue_and_does_not_replace_global_strategy(self):
        version=R.freeze_native_h9(self.root,arm='breakout_none')['native_h9_version']
        global_source=self.root/'strategies/qfthin_bo1.py';global_source.write_bytes(b'PRESERVED_GLOBAL_BO1')
        R.preregister_native_h9(self.root,version);plan,fields=R._local_fields(self.root,S.state_locked(self.root))
        self.assertEqual((fields['param_id'],fields['stage']),('BO1','LOCAL_DEV_H9'))
        job=Loop._local_reserve(self.root,R);self.assertEqual(Loop._local_reserve(self.root,R),job)
        self.assertEqual(job['param_id'],'BO1');self.assertEqual(job['native_h9_version'],version)
        self.assertEqual(R.preregister_native_h9(self.root,version)['state'],'EXISTING_NATIVE_H9_JOB')
        self.assertEqual(global_source.read_bytes(),b'PRESERVED_GLOBAL_BO1');self.assertEqual(len(S.jobs(self.root)),97);self.f.preserved()

    def test_only_two_frozen_arms_accept_no_external_family_params_or_marker(self):
        for bad in ('mean_reversion','BO2','trend','',True,None,{'arm':'breakout_none'}):
            with self.assertRaisesRegex(ValueError,'arm_not_frozen'):R.freeze_native_h9(self.root,arm=bad)
        for kwargs in ({'family':'breakout'},{'param_id':'BO2'},{'stoploss':-.05}):
            with self.assertRaises(TypeError):R.freeze_native_h9(self.root,**kwargs)
        version=R.freeze_native_h9(self.root,arm='breakout_none')['native_h9_version'];p=self.root/'freeze/native_h9_inputs'/version/'MANIFEST.json'
        original=p.read_bytes()
        for key,value in [('native_h9_arm','trend_none'),('param_id','P1'),('analysis_config_policy','IGNORE'),('strategy_class','QFThinP1')]:
            v=json.loads(original);v['identity'][key]=value;p.write_bytes(S.canonical(v)+b'\n')
            with self.assertRaises(ValueError):R.native_h9_context(self.root,version)
        p.write_bytes(original)
        self.assertEqual(R.native_h9_context(self.root,version)['native_h9_plan']['param_id'],'BO1')

    def test_breakout_only_removes_proven_dead_atr_with_every_other_ast_node_equal(self):
        original=History.render_gated_strategy(S.render(History.frozen_row('breakout'),'BO1'),'breakout',{'gate':'NONE'})
        expected=ast.parse(original);klass=next(n for n in expected.body if isinstance(n,ast.ClassDef))
        methods={n.name:n for n in klass.body if isinstance(n,ast.FunctionDef)}
        before_methods={k:ast.dump(methods[k],include_attributes=False)for k in ('populate_entry_trend','populate_exit_trend')}
        dead=next(n for n in methods['populate_indicators'].body if isinstance(n,ast.Assign)and isinstance(n.targets[0],ast.Subscript)and isinstance(n.targets[0].slice,ast.Constant)and n.targets[0].slice.value=='atr')
        methods['populate_indicators'].body.remove(dead)
        actual=ast.parse(R._native_h9_strategy('breakout_none'))
        self.assertEqual(ast.dump(actual,include_attributes=False),ast.dump(expected,include_attributes=False))
        functions={n.name:n for n in ast.walk(actual)if isinstance(n,ast.FunctionDef)}
        self.assertEqual({k:ast.dump(functions[k],include_attributes=False)for k in before_methods},before_methods)
        self.assertEqual(History.render_gated_strategy(S.render(History.frozen_row('breakout'),'BO1'),'breakout',{'gate':'NONE'}),original)
        unsafe=original.replace("dataframe['close'] > dataframe['high_n'].shift(1)","(dataframe['atr'] > 0) & (dataframe['close'] > dataframe['high_n'].shift(1))")
        self.assertNotEqual(unsafe,original)
        with patch.object(History,'render_gated_strategy',return_value=unsafe):
            with self.assertRaisesRegex(ValueError,'atr_not_proven_dead'):R._native_h9_strategy('breakout_none')


class NextArmPackaging(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.old=self.original('10050','P1','a'*64,'UNKNOWN');self.new=self.original('10051','BO1','b'*64,'PASS')

    def original(self,item,param,version,status):
        value={'item':item,'param_id':param,'native_h9_version':version,'native_h9_profile':R.NATIVE_H9_PROFILE,
               'attempt_id':version,'research_status':'LOCAL_UNSIGNED_COMPLETE',
               'lookahead':{'analysis_status':status},'recursive':{'analysis_status':status}}
        path=self.root/'items'/item/'result.json';S.atomic(path,value)
        return {'item':item,'param_id':param,'native_h9_version':version,'attempt_id':version,
                'stage':'LOCAL_DEV_H9','status':'LOCAL_RESULT_READY','result_sha256':S.file_hash(path)}

    def test_old_unknown_durable_hold_never_revalidated_or_signed_and_new_bo1_progresses(self):
        import pack_new as P,result_delivery as D
        old_bytes=(self.root/'items/10050/result.json').read_bytes()
        with patch.object(S,'jobs',return_value=[self.old,self.new]), \
             patch.object(P,'package',return_value={'kind':'NATIVE_H9_FULL_TEST_PACKAGE'})as package, \
             patch.object(D,'queue',return_value={'status':'ALREADY_VERIFIED'})as light:
            report=Refresh.native_prepare_h9_package(self.root,signer='INERT_RAM_OBJECT')
        self.assertEqual(report['package_id'],'research-01-item10051-BO1-r55h9v1')
        self.assertEqual(report['held_originals_before'],1);self.assertEqual(package.call_args.args,(self.root,'10051','BO1'));self.assertEqual(package.call_count,1)
        self.assertEqual(light.call_args.args[:3],(self.root,'10050','P1'))
        self.assertEqual((self.root/'items/10050/result.json').read_bytes(),old_bytes)
        hold=self.root/'items/10050/native_package_hold.json';first=hold.read_bytes();value=json.loads(first)
        self.assertFalse(value['current_source_revalidation']);self.assertFalse(value['signature_or_full_package']);self.assertEqual(value['result_sha256'],self.old['result_sha256'])
        with patch.object(S,'jobs',return_value=[self.old]),patch.object(P,'package')as package,patch.object(D,'queue',return_value={'already':True}):
            report=Refresh.native_prepare_h9_package(self.root,signer='INERT')
        package.assert_not_called();self.assertEqual(hold.read_bytes(),first);self.assertEqual(report['state'],'WAIT_H9_ANALYSIS_ORIGINALS');self.assertFalse(report['blocks_L1'])

    def test_pass_without_aggregate_analysis_key_still_requires_packager_and_at_most_one_package(self):
        import pack_new as P
        third=self.original('10052','BO1','c'*64,'PASS')
        with patch.object(S,'jobs',return_value=[self.new,third]),patch.object(P,'package',return_value={'kind':'NATIVE_H9_FULL_TEST_PACKAGE'})as package:
            report=Refresh.native_prepare_h9_package(self.root,signer='INERT')
        self.assertEqual(report['state'],'H9_FULL_TEST_PACKAGE_QUEUED');self.assertEqual(package.call_count,1)

    def test_changed_old_result_or_wrong_param_never_reaches_packager(self):
        import pack_new as P
        for bad in (dict(self.old,result_sha256='f'*64),dict(self.old,param_id='BO2')):
            with patch.object(S,'jobs',return_value=[bad,self.new]),patch.object(P,'package')as package:
                report=Refresh.native_prepare_h9_package(self.root,signer='INERT')
            self.assertEqual(report['state'],'WAIT_H9_PACKAGE_REPAIR');package.assert_not_called()

    def test_known_nonapplicable_gate_or_sample_wait_does_not_block_later_eligible_original(self):
        import pack_new as P,result_delivery as D
        path=self.root/'items/10050/result.json';v=S.load(path);v.pop('lookahead');v.pop('recursive');S.atomic(path,v);self.old['result_sha256']=S.file_hash(path)
        for error in (Gate.AnalysisEvidenceRequired('legacy missing original evidence'),ValueError('native_h9_sample_insufficient_no_execution_package')):
            with patch.object(S,'jobs',return_value=[self.old,self.new]),patch.object(P,'package',side_effect=[error,{'kind':'NATIVE_H9_FULL_TEST_PACKAGE'}])as package,patch.object(D,'queue',return_value={'inert':True}):
                report=Refresh.native_prepare_h9_package(self.root,signer='INERT')
            self.assertEqual(report['package_id'],'research-01-item10051-BO1-r55h9v1');self.assertEqual(package.call_count,2)


if __name__=='__main__':unittest.main()
