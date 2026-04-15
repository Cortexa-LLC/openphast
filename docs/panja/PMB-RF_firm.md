PHAST RF Receiver Box Rev 3.02


PHAST To RF Receiver Box Function Ids

________________________________________________________________
10  GET_SETTINGS

Returns RF Receiver Box settings.

Data[0] Debug mode.  1 = On, 0 = Off. 
Data[1] Scan timer value.  Valid range 30-60ms.  Default = 40ms.
Data[2] Quiet timer value. Valid range 15-30ms.  Default = 20ms.
Data[3] Activity timer value.  Valid range 80-255.  Default = 95ms.
Data[5] Garbage timer MSByte.
Data[6] Garbage timer LSByte.  Valid range 0-1000ms.  Default = 400ms. 

________________________________________________________________
11 DEBUG_MODE

Data[0] 1 = Debug mode on.  0 = Debug mode off.
 Not to be used by landmark. 

________________________________________________________________
12 SET_SCAN

Data[0] Scan timer value.  Valid range 30-60ms.  Default = 40ms.
 Determines how long Echelon will look for quiet period between data frames. 

________________________________________________________________
13 SET_QUIET

Data[0] Quiet timer value.  Valid range 15-30ms.  Default = 20ms.
 Determines length of valid quiet period between data frames.  Has a direct effect on signal capture. 

________________________________________________________________
14 SET_ACTIVITY 

Data[0] Activity timer value.  Valid range 80-255ms.  Default = 95ms.
 Determines how quickly a release message will be sent.
 


________________________________________________________________
15 SET_GARBAGE 

Data[0] MSByte, garbage timer value.
Data[1] LSByte, garbage timer value.
 Valid range 0-1000ms.  Default = 400ms.  Determines how quickly  a release message will sent when the signal has deteriorated, but is still present.

________________________________________________________________
16 LED_FEEDBACK 

Allows Phast system to enable or disable LED feedback.

Data[0] Enables or disables Link led.  Non-zero = enabled. 0 = disabled.
Data[1] Enables or disables Signal led.  Non-zero = enabled. 0 = disabled.

Acknowledge Responses, Error Codes

Data[0] New feedback setting for Link led.
Data[1] New feedback setting for Signal led.



RF Receiver Box To PHAST Function Ids

________________________________________________________________
1 CHANNEL_PRESS

Data[0] Channel ID.  0-255.

________________________________________________________________
2 CHANNEL_RELEASE

Data[0] Channel ID.  0-255.

________________________________________________________________
3 PRESS

________________________________________________________________
4 RELEASE
 

PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT PMB-RF_firm  SAVEDATE  \* MERGEFORMAT 11/16/98 3:24 PM 



