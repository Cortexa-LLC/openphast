PHAST DTMF Card  Rev 3.02

PHAST Messages

Message, data bytes Description  
1 Get Status
This causes the DTMF card to return its current status.  See response 31.

2 Get Update, Feedback Status
This causes the DTMF card to return Update and Feedback settings.  (see messages 9 and 10.)

3 Setup 
Allows manual configuration of the Control Register, used mainly for debugging.

Data[0] New Control register settings.

DTMF AUDIO Bit 0 1 Enabled, 0 Disabled 
PLAY AUDIO Bit 1 1 Enabled, 0 Disabled 
CPUOUT AUDIO Bit 2 1 Enabled, 0 Disabled
REFON AUDIO Bit 3 1 Enabled, 0 Disabled
NOT USED Bit 4
NOT USED Bit 5
OUT AUDIO Bit 6 1 Enabled, 0 Disabled
OFF HOOK Bit 7 1 Off hook, 0 On hook.

4 Setup M8888
Allows manual configuration of the M8888 Register, used only for debug.

Data[0] New M8888 register settings.

5 DTMF Duration
Toggles between long and short DTMF pulses (default is short).

Data[0] Non-Zero = 102 ms pulses, Zero = 50 ms pulses

6 Burst Send
Sends single DTMF pulse.

Data[0] DTMF data 0 -16 (see table 1)

‘1’ = 1 ‘2’ = 2 ‘3’ = 3
‘4’ = 4 ‘5’ = 5 ‘6’ = 6
‘7’ = 7 ‘8’ = 8 ‘9’ = 9
‘0’ = 10 ‘*’ = 11 ‘#’ = 12
‘A’ = 13 ‘B’ = 14 ‘C’ = 15
‘D’ = 16
 (Table 1.)

7 Group Send
Sends multiple DTMF pulses. Assumes card is off-hook.

Data[0] Group length
Data[1..19] DTMF data, maximum length 20 (see table 1)

8 Pickup and Dial #
Picks up, listens for valid dial tone, dials number.  Assumes card is on-hook.

Data[0] Group length
Data[1..19] DTMF data, maximum length 20 (see table 1)

9 Update Enable
Determines which items in the Status variables are updated.

Data[0] Status1 Variable

DTMF Data send status Bit 0
Loop status Bit 1 
Valid DTMF received Bit 2
DTMF pulse length mode Bit 3
Detect status Bit 4
Ring In status Bit 7

Data[1] Status2 Variable

Fast busy status Bit 0
Busy status Bit 1
Dial tone status Bit 2
Ring back status Bit 3

1 = Enable, 0 = Disable.  See response 1 for more information.

10 Feedback Enable
Determines which items in the Status variables cause response messages.

Data[0] Status1 Variable

Bit usage is the same as in Message 9.

Data[1] Status2 Variable

Bit usage is the same as in Message 9.

1 = Enable, 0 = Disable.  See response 1 for more information.

11 Pickup
Causes the Card to ‘Pick-Up’

12 Hangup
Causes the Card to ‘Hang-Up’

13 DTMF Audio Enable
Toggles DTMF Audio out, not necessary when using Messages 6, 7, and 8

Data[0] Non-Zero = Enable, Zero = Disable

14 Play Audio Enable
Toggles audio In.

Data[0] Non-Zero = Enable, Zero = Disable

15 CPU Audio Enable
Toggles CPU audio out.

Data[0] Non-Zero = Enable, Zero = Disable

16 RefOn Enable
Toggles Reference audio out.

Data[0] Non-Zero = Enable, Zero = Disable

17 Out Audio Enable 
Toggles audio out.

Data[0] Non-Zero = Enable, Zero = Disable

20 Dial Tone Check Time
Allows manual setting of Valid Dial Tone Time-out.

Data[1] Data is a # between 0..50.  Time-out = # X 100 ms





PHAST Responses

Message, data bytes Description  
31 Status Update

Status1[1] Status1 variable.
Changed1[1] Changes in Status1 since last message.
Status2[1] Status2 variable.
Changed2[1] Changes in Status2 since last message.
Control[1] Control register (see PHAST message 2).
Message Count[1] Used for debugging.

If card is On-Hook… (Control register, bit 7)
CID Data[0..69] Character Caller ID data.

If card is Off-Hook… (Control register, bit 7)
DTMF Data[1] DTMF pulse data from remote location.  Valid only if  Status1, bit 3 is high.

32 Update, Feedback Status Update 

Update1[1] Items in Status1 that are currently being updated.
Feedback1[1] Items in Status1 that will cause a Status Update  message to be sent when a change occurs.

Update2[1] Items in Status2 that are currently being updated.
Feedback2[1] Items in Status2 that will cause a Status Update  message to be sent when a change occurs.

33 Caller ID Error

If this message is sent, it means that after the first incoming ring the card could not detect any valid CID signal.












Status1 Register descriptions

DTMF Data send status Bit 0 1 = DTMF is being sent.
  0 = Ready for next DTMF code.

Loop status Bit 1 1 = When Offhook means phone line is good.
  0 = When Offhook means phone line is bad.

Valid DTMF received Bit 2 1 = Means message contains valid DTMF.
  0 = No DTMF present in current message.

DTMF pulse length mode Bit 3 1 = Long DTMF pulse length.
  0 = Normal, short DTMF pulse length.

Detect status Bit 4 Used for dial tone, fast busy and busy     detection.  Should always be Updated (see    PHAST message 9).

Ring In status Bit 7 1 = Ring present.
  0 = No ring present.

Status2 Register descriptions

Fast busy status Bit 0 1 = Fast busy present.
  0 = No fast busy present.

Busy status Bit 1 1 = Busy present.
  0 = No busy present.

Dial tone status Bit 2 1 = Dial tone present.
  0 = No dial tone present.

Ring back status  Bit 3 1 = Ring back present.
   0 = No ring back present.
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst8093  SAVEDATE  \* MERGEFORMAT 06/09/98 4:58 PM 



