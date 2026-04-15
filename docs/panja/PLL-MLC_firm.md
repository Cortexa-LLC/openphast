PHAST Swimmer  Rev 3.01


PHAST To Swimmer Function IDs
________________________________________________________________
1  GET_STATUS

Returns detailed swimmer status.

Data[0] Current light level. 
Data[1] Button press state.
 0 = Released, 1 = Pressed, 2 = Held. 
Data[2] Button attachment state.  1 = Attached, 0 = Disconnected.
Data[3] Current LED level, 0-255.

The above data will be sent as an acknowledgment to ALL incoming and outgoing functions.

Data[4] Default on level, 0-100.
Data[5] Default LED off level, 0-255.
Data[6] Default LED on level, 0-255.
Data[7] On Rate, 0-255.  
Data[8] Dim Rate, 0-255. 
Data[9] Hold Delay, 0-255.
Data[10] MSByte Maximum Triac Value. 
Data[11] LSByte Maximum Triac Value. 
Data[12] MSByte Minimum Triac Value. 
Data[13] LSByte Minimum Triac Value.
Data[14] Ramp settings.

________________________________________________________________
2 CONFIGURE_FLASH
 
Write configuration settings to FLASH.

Data[0] MSByte Maximum Triac Value.  Normal value = 35. = 0x23
Data[1] LSByte Maximum Triac Value.  Normal value = 40. = 0x28
 Valid range for Maximum triac value is 9000-38800.  Maximum triac value must be less than minimum triac value and must be a multiple of 100.  Default is 9000. 




Data[2] MSByte minimum triac value.  Normal value = 152. = 0x98 
Data[3] LSByte minimum triac value.  Normal value = 88. = 0x58
Valid range for minimum triac value is 9200-39000.  Minimum triac value must be greater than maximum triac value and must be a multiple of 100.  Default is 39000.

Data[4] On rate.
 Time in tenths of seconds necessary for a ramp from 0-100 or 100-0.  On Rate is used when the button is tapped.

Data[5] Dim rate.
 Time in tenths of seconds necessary for a ramp from 0-100 or 100-0.  Dim Rate is used when the button is pressed and held.

Data[6] Hold delay.
 Time in tenths of seconds necessary for a button press to become a press-hold.

Data[7] Ramp settings.
 0b001 = Use internal ramp rates only.
 0b010 = No dimming, 0 or 100 levels only.
 0b100 = Minimum ramp rate (1 second) enforced.

 Dimmer 0b000
 Switch 0b011
 Magnetic 0b100

Acknowledge Response

Status data.  Subset of function #1.

________________________________________________________________
3 CONFIGURE
 
Write configuration settings to RAM.

Data[0] Default LED off value.
Data[1] Default LED on value.
 0-20 appear dim, 255 is full on.

Data[2] Attach or disconnect  button.  Non-zero = Attached, 0 = disconnected.

Data[3] Default On Level.  Valid range 0-100.


Acknowledge Response

Status data.  Subset of function #1.

________________________________________________________________
4 SET_LED 

Allows Phast system to control brightness of Swimmer’s LED.

Data[0] Set LED, 0-20 appear dim, 255 is full on.  Other actions, such as a button press, may override this command’s effects.

Acknowledge Response

Status data.  Subset of function #1.

________________________________________________________________
5 REMOTE_PRESS 

Allows Phast system to remotely control Swimmer.

Data[0] Remote press state.  Non-zero = Press, 0 = Release.

Acknowledge Response

Status data.  Subset of function #1.

________________________________________________________________
6 GO_TO_LEVEL 

Allows Phast system to set level of dimmer.

Data[0] Target level.  Valid range 0-100.  If value is > 100 and the Swimmer is currently ramping, it will stop ramping and hold its current level.

Data[1] Enable target feedback.  If non-zero, feedback will be provided when Swimmer reaches its target level.  If zero, no feedback will be sent.  Set this byte to 0 when performing a “house lights off” or similar function.

Data[2] Use default dim rate.  If non-zero, default dim rate will be used instead of the following ramp times data.



Data[3] MSByte of ramp time in seconds.  
Data[4] LSByte of ramp time in seconds.
 Invalid if Data[3] (use default dim rate) is non-zero.

Data[5] MSByte of ramp time in milliseconds.
Data[6] LSByte of ramp time in milliseconds.
 Invalid if Data[3] (use default dim rate) is non-zero.

Acknowledge Response

Status data.  Subset of function #1.






Swimmer To PHAST Function Ids

________________________________________________________________
10 RAMP_COMPLETED

Subset of function #1.

________________________________________________________________
11  ATTACHED_BUTTON_EVENT

Subset of function #1.

________________________________________________________________
12  UNATTACHED_BUTTON_PRESS

Subset of function #1.

________________________________________________________________
13  UNATTACHED_BUTTON_RELEASE

Subset of function #1.

PAGE  


PAGE  2
 FILENAME  \* MERGEFORMAT PLL-MLC_firm.doc  SAVEDATE  \* MERGEFORMAT 11/10/98 2:33 PM 



