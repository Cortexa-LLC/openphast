PHAST Audioease Touchpad Phastlink Interface Rev 3.02


PHAST To ATP Function IDs
________________________________________________________________
GET_ZONE_DATA_IN

Returns last reported state of Audioease touchpanels.

Acknowledge Response

Data[0] ClockEnable.  Shows which zones are displaying the current time.
 Bit 0 = Zone1.  1 = time displayed, 0 = Phast provided data.
 Bit 1 = Zone2.
 Bit 2 = Zone3 etc…

Data[1..8] Zone1 data in.  See table 1 for data in format.
Data[9..16] Zone2 data in.
Data[17..24] Zone3 data in.
Data[25..32] Zone4 data in.
Data[33..40] Zone5 data in.
Data[41..48] Zone6 data in.
Data[49..56] Zone7 data in. 
Data[57..64] Zone8 data in.

________________________________________________________________
2 GET_ZONE_DATA_OUT
 
Returns current zone data out (Data sent by Phast to Touchpanels).

Acknowledge Response

Data[0] ClockEnable.  Shows which zones are displaying the current time.  (See function #1 for format details.)

Data[1..9] Zone1 data out.  See table 2 for data out format.
Data[10..18] Zone2 data out.
Data[19..27] Zone3 data out.
Data[28..36] Zone4 data out.
Data[37..45] Zone5 data out.
Data[46..54] Zone6 data out.
Data[55..63] Zone7 data out. 
Data[64..72] Zone8 data out.

________________________________________________________________
3 SET_ZONE 

Allows control of one Zone.

Data[0] Zone #.  Valid range 1-8.

Data[1] ClockEnable.  Boolean value.  If non-zero, clock enabled for zone specified by Data[0] only.  If zero, clock is disabled for zone specified by Data[0] only.

Data[2..10] Zone data out.  See table 2 for data out format.


________________________________________________________________
4 SET_ALL_ZONES 

Allows control of all Zones with one message.

Data[0] ClockEnable.  Determines which zones will display the current time.  (See function #1 for format details.)

Data[1..9] Zone1 data out.  See table 2 for data out format.
Data[10..18] Zone2 data out.
Data[19..27] Zone3 data out.
Data[28..36] Zone4 data out.
Data[37..45] Zone5 data out.
Data[46..54] Zone6 data out.
Data[55..63] Zone7 data out. 
Data[64..72] Zone8 data out.















ATP To PHAST Function IDs
________________________________________________________________
10 ZONE_UPDATE

Provides Phast system with Zone status.  Message sent when a Zone key is pressed and released.

Data[0] Zone Activity.  Bit field determines which Zone or Zones were responsible for message activity.  

 Bit 0 = Zone1.  1 = activity, 0 = no activity.
 Bit 1 = Zone2.
 Bit 2 = Zone3 etc…
 Note: It’s possible more than one Zone may be active at a time.

Data[1] ClockEnable.  Shows which zones are displaying the current time.  (See function #1 for format details.)

Data[2..9] Zone data in.
Data[10..17] Additional Zone data in.
Data[18..25] Additional Zone data in.
Etc…

________________________________________________________________
PRESS

Identify button pressed.  Not sent if device is in Identify mode.

________________________________________________________________
RELEASE

Identify button released.  Not sent if device is in Identify mode.













________________________________________________________________
Table 1, Zone Data In.

 Bit # Button/Function Value Device
Byte 1
0 Off n/a Both
1 All  n/a Both 
2 PM  n/a Touchpad
3 Record n/a Both
4 Daily n/a Touchpad
5 Clear n/a Touchpad
6 Store n/a Touchpad
7 Program n/a Touchpad
Byte 2
 0 Privacy n/a Both
 1 Seek (Remote Rand) n/a Both
 2 Volume n/a Touchpad
 3 Up n/a Touchpad
 4 Down n/a Touchpad
 5 Treble n/a Touchpad
 6 Bass n/a Touchpad
 7 All Enable/Disable jumper. n/a Touchpad
  0 = Disable, 1 = Enable
Byte 3
 n/a Keypad #  0-9 Both
 n/a A-D 10-13 Remote
 n/a Exit 14 Remote
  See Byte 4 for 0 condition. 
Byte 4
 n/a No key depressed (Byte 3). 0 Both
 n/a AM 1 Both
 n/a FM 2 Both
 n/a Tape 3 Both
 n/a Disc 4 Both
 n/a Aux1 5 Both
 n/a Aux2 6 Both
 n/a Key pressed (Byte 3). 7 Both
 n/a TV 8 Remote n/a VCR 9 Remote n/a LD 10 Remote n/a SAT 11 Remote n/a TV GRID 12 Remote n/a DISPLAY 13 Remote n/a REW 14 Remote n/a FF 15 Remote

Byte 5
 0 Time On n/a Touchpad
 1 Minutes n/a None
 2 Hours n/a None
 3 Time Off n/a Touchpad
Byte 6
 0 Stop n/a Remote
 1 1 Gang Keypad n/a Touchpad
 2 2 Gang Keypad n/a Touchpad
 3 3 Gang Keypad n/a Touchpad

Byte 7
 0 Channel Up n/a Remote
 1 Channel Down n/a Remote
 2 Menu n/a Remote
 3 Play n/a Remote
 4 On-line bit, always = 1 n/a Touchpad
 5 Mute n/a Remote
 6 Volume Down n/a Remote
 7 Volume Up n/a Remote
Byte 8
 0 Up Arrow n/a Remote
 1 Right Arrow n/a Remote
 2 Down Arrow n/a Remote
 3 Left Arrow n/a Remote
 4 Enter n/a Remote
 5 Pause n/a Remote
 6 Jump n/a Remote
 7 Frame error n/a Touchpad
  1 = Error, 0 = Ok.




















________________________________________________________________
Table 2, Zone Data Out.

 Bit # Control Function/LED Value
Byte 1
0 PM n/a
1 All  n/a 
2 Privacy n/a
3 Daily n/a
4 Record n/a
5 Volume n/a
6 Treble n/a
7 Bass n/a
Byte 2
 n/a AM 1
 n/a FM 2
 n/a Tape 3
 n/a Disc 4
 n/a Aux1 5
 n/a Aux2 6
Byte 3
 0 Seek n/a
 1 Decimal Point n/a
 2 Time Off n/a
 3 Time On n/a
 7 Colon n/a
Byte 4
 n/a 1st  digit of display 0-13 (See Table 3)
Byte 5
 n/a 2nd digit of display 0-13
Byte 6
 n/a 3rd digit of display 0-13
Byte 7
 n/a 4th digit of display 0-13


Byte 8
 0 #8 n/a
 1 #9 n/a
 2 #10 n/a
 3 PGM n/a
 4 PM (key) n/a
 5 Flag, 1 = Display ROM Ver. n/a
 6 Flag, 1 = Display CPU E Ver. n/a

Byte 9
 0 #0 n/a
 1 #1 n/a
 2 #2 n/a
 3 #3 n/a
 4 #4 n/a
 5 #5 n/a
 6 #6 n/a
 7 #7 n/a

________________________________________________________________
Table 3, display format.

Value Display
0  0
1  1
2  2
3  3
4  4
5  5
6 6
7  7
8  8
9  9
10  Blank
11  "E", for Error
12  "H", for Ok
13 "-"

PAGE  


PAGE  4
 FILENAME  \* MERGEFORMAT PLH-TPW_firm.doc  SAVEDATE  \* MERGEFORMAT 02/23/99 11:52 AM 



