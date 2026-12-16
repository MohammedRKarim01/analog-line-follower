Version 4
SymbolType CELL
CIRCLE Normal -40 24 40 104
LINE Normal 0 0 0 24
LINE Normal 0 104 0 128
LINE Normal 40 64 64 64
TEXT 0 64 Center 3 M
TEXT -12 12 Right 1 +
TEXT 52 52 Center 0 spd
WINDOW 0 48 -8 Left 2
WINDOW 3 48 16 Left 2
SYMATTR Value TT_MOTOR
SYMATTR Prefix X
SYMATTR Description TT gear motor electrical twin TT_MOTOR. spd = back-EMF (V), proportional to wheel speed.
PIN 0 0 NONE 0
PINATTR PinName +
PINATTR SpiceOrder 1
PIN 0 128 NONE 0
PINATTR PinName -
PINATTR SpiceOrder 2
PIN 64 64 NONE 0
PINATTR PinName spd
PINATTR SpiceOrder 3
