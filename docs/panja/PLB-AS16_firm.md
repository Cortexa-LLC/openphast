PHAST Audio Switch   Rev 3.14

PHAST Messages

All Audio Switch commands using output channel:
The output channel can be any number from 0 to 48, as designated by:.  
*All = Channel 0 sets all outputs to the input selected in byte 2.  
*Stereo = Channel 1-16 sets both left and right stereo channels.
*Mono =  Channel 17-32 sets the left channel only, and channel 33-48 switches just the right channel.  Some messages support stereo only.

Message, data bytes Description  
1 Switch Input
Output Channel[1]  Output Channel (Audio zone) to change
Input Channel[1] Input Channel to Select for this output
This switches the selected output channel to use the input channel specified. Switching to input channel 0 turns the channel off, as well as the LED indicator on the front of the Switch.

2 Set Volume
Output Channel[1]  Output Channel  *Stereo, Mono, and All
Volume[1] New Volume level (0-100)
This sets the volume level.  

3 Set Balance
Output Channel[1]  Output Channel  *Stereo, and All
Balance[1] New Balance (0-100)
This sets the Stereo Balance for the selected output channel.  A value of 0 is left on only, 50 is Left and right both play at Selected volume, and 100 is right only.
  
4 Set All
Output Channel[1]  Output Channel  *Stereo, and All
Input Channel[1] Input Channel
Volume[1] Volume  (0-100)
Balance[1] Balance (0-100)
Bass[1] Bass  (0-100)
Treble[1] Treble  (0-100)
Loudness[1] Loudness
This sets all settings at once - input channel, Volume, Balance, Bass, Treble and Loudness.  If a mono output channel is used, only input channel and volume settings are changed, all others are ignored.

5 Ramp Volume Version 3.14
Output Channel[1]  Output Channel  *Stereo and All. Mono is not supported.
Target Volume[1] Target Volume level (0-100)
Stop Ramp[1] 1 = Stop Ramping, 0 = Go.
This ramps the volume towards the target until a new message is received with the stop bit set.  If no stop message is received, ramping stops at the target volume.

6 Set Bass
Output Channel[1]  Output Channel  *Stereo, and All
Bass[1] New Bass level (0-100)
This sets the Bass Level, and is internally mapped to 13 levels.  50 is flat, 0 is -6db, and 100 is +6db boost.


7 Set Treble
Output Channel[1]  Output Channel  *Stereo, and All
Treble[1] New Treble level (0-100)
This sets the Treble Level, and is internally mapped to 13 levels.  50 is flat, 0 is -6db, and 100 is +6db boost.

8 Loudness
Output Channel[1]  Output Channel  *Stereo, and All
Loudness[1] Loudness (0 = flat, 1 = Loudness ON)
This turns Loudness off or on.

9 Mute
Output Channel[1]  Output Channel  *Stereo, Mono, and All
Mute[1] Mute Volume, 0=Mute off
A value of 0 terminates muting and returns to the previous volume level.  A value greater than 0 mutes the channel by temporarily setting the volume to the Mute value. For this reason a mute value greater than 20 is not recommended.

10 Get Settings
Output Channel[1]  Output Channel  *Stereo
This causes the Switch to return all settings for this channel - see response.

11 Set LED Mode
Mode[1]  New LED Mode (1-2)
An LED mode of 0 turns the LEDs off.  Mode 1 turns on the LED corresponding with each output channel that is ON.  Mode 2 lights the LEDs whenever a signal is sensed on the corresponding stereo input channel (1-16).  Mode 4 is the same as mode 2, except it shows left and right status of channels 1-8; the top row is left, and the bottom row is right.  Mode 3 is the same as mode 2, except it only changes the LED when the actual message is sent, so the LEDs show signal present but do not change frequently like mode 2.  Mode 2 and 4 may cause irritating flashing lights.  Mode 1 is the default.

12 Set LEDS
LED State[2]  New LED state
This sets the LED mode to 0, and lights the LEDs where byte 0 bit 0 is LED 1, and byte 1 bit 7 is LED 16.

13 Signal Sensing configuration
Sense Timer[1]  Milliseconds before checking next channel.
Off Threshold[1] Number of successive OFFs before message is sent
This adjusts the settings for Signal sensing.  The Sense timer determines how long to wait before checking the next channel; the minimum is 5 milliseconds, except a value of 0 turns off signal sensing messages.  Off Threshold controls how long a channel must be off before a message is sent, and each increment corresponds to about 200 milliseconds of wait time.  A value of 8 waits almost 2 seconds before a channel is considered off and a message is sent.  A value of 5 waits about 1 second and works very well.  A setting of less than 3 generates more traffic, and is more likely to send off messages during quiet passages of music.  The default for signal sensing is off, and the recommended values are 5 and 5.
  
14 SWITCH_ALL_CHANNELS Version 3.14
Data [0..15] Input channels connected to output channels (audio zones) 1..16.

Use:
Data[X] = input channel(s) connected to output channel X + 1.
X = 0..15.  Possible input channel values are *Stereo and *Mono.  A value of 0 turns the output channel off.  A value greater than 48 will have no effect on the current output state.

15 SET_ALL_VOLUMES Version 3.14
Data [0..15] Volume levels for output channels 1..16.

Use:
Data[X] = volume level for output channel X + 1. X = 0..15.
Valid range for output channel volume is 0-100.

16 SWITCH_AND_SET_ALL Version 3.14
Data[0..31] Combination of messages 14 and 15.

Use:
Data[0] = output channel connected to input channel 1.
Data[1] = volume level for output channel 1.
Data[2] = output channel connected to input channel 2.
Data[3] = volume level for output channel 2.
Etc…
PHAST Responses

Message, data bytes Description  
1-10 All channel based commands Version 3.14
Output Channel[1]  Output Channel 
Input Channel[1] Input Channel Left
Input Channel[1] Input Channel Right
Volume[1] Stereo Volume
Balance[1] Stereo Balance
Left Volume[1] Left Volume
Right Volume[1] Right Volume
Bass[1] Bass
Treble[1] Treble 
Loudness[1] Loudness
Mute[1] Left channel muting
Mute[1] Right channel muting
All values are the same format as incoming messages (ie: 0-100), after change.

Note, Version 3.14: if you send messages 1-10 with the target channel specified as a 0, no data will accompany the response.  Furthermore if you send function #5 (Ramp Volume) with target channel 0 specified, the switcher will attempt to send 16 “target reached” messages.  The landmark system will most likely see only one of them because they will be sent so quickly that each successive message will overwrite the previous message before it can be sent.

11 LED mode
Mode[1]  LED mode (0-2)
This reflects the new LED mode.

12 LED state
State[1]  LED state
This reflects the new LED state.

13 Signal Sensing
SignalL1[1]  Left Channels 1-8
SignalL2[1]  Left Channels 9-16
SignalR1[1]  Right Channels 1-8
SignalR2[1]  Right Channels 9-16
Off Threshold[1] Off Threshold
Signal Timer[1] Signal Timer
Module Number[1] Signal Sensor module information
This reflects the current signal sensing state of all channels, as well as signal sensing settings.  SignalL1 and SignalL2 are boolean bit-fields for the Left channels, where 1 means a signal is present, 0 means no signal is present.  The least significant bit is Channel 1.  SignalR1 and 2 do the same for the right channels.  The separate Left and Right bit-fields also correspond to mono inputs 17-33 and 34-48 respectively.  To accurately determine the state of a stereo input, the left and right bit-fields should be or-ed together.  The signal sensor module number is 0 if the 1.0 on/off signal sensor is installed, and will be random if no module is installed.


14 SWITCH_ALL_CHANNELS Version 3.14
This message provides an acknowledge only, no extra data is sent.

15 SET_ALL_VOLUMES Version 3.14
This message provides an acknowledge only, no extra data is sent.

16 SWITCH_AND_SET_ALL Version 3.14
This message provides an acknowledge only, no extra data is sent.


Version Changes

Version 3.06 - Audio-off was affecting additional channels.  Stereo volume commands were returning the output to stereo mode, even if it should have been mono.

Version 3.07 - Volume changes were not un-muting the mute flag, so the feedback was incorrect.

Version 3.14 - changes by Mike Hoggan 7/9/98:

- Changed so that switchers un-mute when volume or balance command is received.

- Fixed feedback errors (incorrect channel info).

- Fixed and changed Ramp Volume command.  Now main volume is ramped and mono channel volumes are calculated from balance information.  Mono ramps are not supported.

- Added SWITCH_ALL_CHANNELS, SET_ALL_VOLUMES and SWITCH_AND_SET_ALL messages.






Serial Port Command Structure

The serial port on the PHAST Audio switch is set for 4800 baud, 8 data bits, No parity and 1 stop bit.  All commands as outlined below are ASCII character strings, terminated with Carriage Return / Line Feed.  (CR/LF = 0x0D0A).

The first character of a serial command must be either a question mark or an exclamation point.  The question mark is used to get feedback and status from the switch.  The exclamation point is used to send a command to the switch.
Responses are prefixed with an asterisk (*).  All switch commands must be followed by a valid output channel number.  

A Channel number of 0 sends the command to all channels.  Commands to channels 1-16 affect both left and right stereo pairs.  Channels 17-48 are supplied to simplify mono operation of the switch.  Commands to channels 17-32 affect the left output of stereo channels 1-16 respectively, and commands to channels 33-48 affect the right output.  Bass, Treble, and loudness are adjustable on stereo channels only.

PHAST Messages

Command parts Description  
? Get status.  A single ? displays help
?C=00  Show state of all channels
?C=nn  Show status of channel (nn = 01-16)

!  Command
C=nn   Output channel (required) 0=All channels
I=nn  Input channel 0=Off
V=nn   Volume Level (0-100)
A=nn   Balance (0-100, 50=Equal L/R, 0=Left only, 100=Right only)
B=nn   Bass Level (0-100, 50=flat)
T=nn   Treble (0-100, 50=flat)
M=nn  Mute (0 = off, 1=Mute)
L=nn   Loudness (0 = flat, 1 = ON)
R=nn  Ramp Volume to level nn
S      Stop Volume ramp

Example:
!C=1 I=3 V=50 Switch output 1 to input 3 and set volume to 50%
*C=01 I=03 V=050 A=050 B=050 T=050 M=0 L=0  Response 

PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT AudioSwitch  SAVEDATE  \* MERGEFORMAT 07/10/98 10:44 AM 



