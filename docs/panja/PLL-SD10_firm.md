PHAST Dimmer    Rev 3.07

PHAST Messages

Message, data bytes Description  
1 Set LEDs
LED [1] LED brightness
This sets the LED brightness.  0-20 appear dim, 254 is full brightness.

2 Get State
This requests the Dimmer to return current state information.

3 Set Dimmer Level
Level[1] New dimmer level
Override[1] Use internal settings = 0, Immediate = 1, Ramp = 2+
This sets the dimmer level. When override=0, the dimmer’s internal settings are used for ramp rate.  If override=1, ramp rates are ignored, and new value takes effect immediately.  If override=2 or more, the dimmer uses the rate set by override, in the same units as the on rate in message 7.

4 Special Ramp  
Level[1] Final Dimmer Level at end of ramp.
Rate[2] Time to complete ramp in tenths of seconds * multiplier.
Feedback[1] Increments to send feedback messages. (keep < 1/sec)
Multiplier[1] Multiplier for rate.
This ramps the light toward the stop level, completing the ramp at the end of the number of seconds specified by rate.  Feedback determines how many percentage points between status message sends, 0 = no feedback.  Multiplier scales the value in seconds, ie: if m=1, Rate is in tenths of seconds; if m=10, rate is in seconds; if m=100 rate is in 10 second increments.  The maximum ramp is therefore rate(max)*m(max)*.1 = 19 days.  Take that competition!  The dimmer uses a smooth long ramp whenever (Multipler >= 10)  and  (Rate >= 10).

5 Push
Button[1] Button state - 1=push, 0=release
This operates the dimmer the same way the button does.  

6 Attach Button
Attached[1] Attach = 1 or Detach = 0 button
LED[1] LED setting (only if detaching button)
This attaches or detaches the button and the dimmer.  This allows the dimmer button to control an entirely different device.  The default is attached at startup.

7 Settings
Curve[11] Light linearization curve
On Rate[1] Default On rate
Dim Rate[1] Default Dim rate
Hold Delay[1] Push & hold delay in tenths of seconds.
OFF LED[1] LED brightness when light is OFF
ON LED[1] LED brightness when light is ON
On Level[1] On brightness Level of light
See the description of each of these values under PHAST Responses 7 and 8.

8 Get settings
This returns the current dimmer settings.


PHAST Responses
Message, data bytes Description  
1-6 Current Dimmer State
10 Button Press
11 Feedback During or at end of a Ramp
Button[1] Button state 1=pressed, 0 = released
LED [1] LED brightness
Level[1] Light brightness
Attached[1] Button is attached to dimmer (or not)
Button is the button state, 1  = pressed, 0 = not pressed.  LED is the current brightness of the LED, and Level is the light brightness.  Attached reflects whether the load is currently attached to the button.  This message is sent upon button press and button release (message 10). The level returned on a release is the target brightness, even if the light is still ramping.  Message 11 is returned at percentage increments only if requested on a long ramp using message 4.

7-8 Current Dimmer Settings
Curve[11] Light linearization curve
On Rate[1] Default On rate (0-100 in tenths of seconds)
Dim Rate[1] Default Dim rate (0-100 in tenths of seconds)
Hold Delay[1] Push & hold delay in hundredths of seconds.
OFF LED[1] LED brightness when light is OFF
ON LED[1] LED brightness when light is ON
On Level[1] On brightness Level of light
These are the settings that control the “feel” and operation of the dimmer’s single button interface.  The first 11 bytes are the curve which make the light brightness appear to be linear.  The On rate determines how quickly the light reaches full intensity (or the ON level)  after a single tap of the button (1=immediate). The dim rate determines how fast to change brightness when the button is held down.  The Hold delay is the number of tenths of seconds the button must be held before dimming begins.  The ON LED value sets the brightness of the LED when the light is on, and the OFF LED value sets the brightness when the light is off.  The On level sets the brightness to stop at after a tap of the button. 
Version Changes

Version 3.04 - Identify mode did not always return the correct number of button presses.

Version 3.05 - A dimmer with a detached button will revert to attached button mode if the network is not sensed for 30 seconds.

Version 3.07 - Magnetic Low Voltage loads no longer resonate under immediate-on conditions.  Button releases now send the target light level even if the dimmer is gradually ramping to that level.  Long ramps (multipler >= 10 and rate >= 10) are smoother, using 1,000 internal increments rather than 100.

PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst4222  SAVEDATE  \* MERGEFORMAT 08/22/97 8:23 AM 



