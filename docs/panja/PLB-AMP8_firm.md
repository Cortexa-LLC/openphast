PHAST Amplifier  Rev 3.04

PHAST Messages

Message, data bytes Description  
1 Mute
Mute[1] Mute bit-field
Mute data bit 0 is channel 1, bit 7 is channel 8.  A 1 means normal, 0 means mute.

2 Set Volume
Channel[1] Output channel
Volume[1] New Volume level
This sets the volume for the specified output channel.  Channel 0 sets all outputs to the new volume level, channel 1 - 4 sets the 4 stereo channels together.  Channel 5 - 12 sets each individual output channel.  At power-up the Amplifier initializes all channels to 0 volume.  (The PHAST system should save the previous levels and set the volume levels when the amp has been powered on.)

3 Get Settings
This causes the Amp to return settings for everything.

4 Save Volume Settings
Causes amp to save current volume levels to EEPROM.


PHAST Responses

Message, data bytes Description  
1-4 Current Settings
Mute[1] Mute bit-field
Volume[8] Volume settings for all channels.
The status of all channels is returned in response to every message.  This message is also returned every time a setting is changed from the back panel of the amp.


Version Changes

Version 3.03 - Added message 4 - Save Volume to EEPROM.

Version 3.04 - Added support for Button push while in ID mode.  LED displays Id when the amp is in ID mode.


PHAST Amplifier

Serial Port Command Structure

The first character of a serial command must be either a question mark or an exclamation point.  The question mark is used to get feedback and status from the Amplifier.  The exclamation point is used to send a command.  Responses are prefixed with an asterisk (*).  All commands must be followed by a valid output channel number.  

A Channel number of 0 sends the command to all channels.  Commands to channels 1-4 affect both left and right stereo pairs.  Channels 5-12 allow simple access to discrete (mono) channels of the amplifier, with channel 5 being the first channel, and 12 the last. 

PHAST Messages

Command parts Description  
? Get status.  A single ? displays help
?C=00  Show state of all channels
?C=nn  Show status of channel (nn = 01-04)

!  Command
C=nn   Output channel (required) 0=All channels
V=nn   Volume Level (0-100)
M=n Mute: 1 = muted, 0 = normal operation.

Example:
!C=1 V=50   Set stereo pair 1 to 50% of full volume.
*C=01 V=50 M=0  Response 

!C=11 V=75   Set mono channel 7 to 75% of full volume.
*C=11 V=75 M=0  Response 

!C=0 V=10 M=1   Set all channels to 10% of full volume and mute.
*C=0 V=10 M=1   Response 

?C=4   Query stereo pair 4 volume level.
*C=04 V=10 M=1  Response 




PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst1390  SAVEDATE  \* MERGEFORMAT 08/22/97 8:21 AM 



