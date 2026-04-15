PHAST 1 Button Switch Rev 3.02

PHAST Messages

Message, data bytes Description  
1 Set LEDs 
LED[1] LED light level 
Byte 1 is LED brightness, 0=off, 255 = full on.  The button affects the LED too.

2 Get State
This returns the state of all buttons, switches and LEDs.

3 Set Switches 
Switch[1] New switch state
This sets the switch outputs of the Switch.  Byte 1 is switch 1,  0 = OFF, 1=ON.
 
4 Attach/Unattach Switch 
Attach[1] Attachment state of button
LED[1] LED light level if detaching button
This attaches the button to the switch, 0 = Not attached, 1=Attached.  By default, the switch is attached to the button.  Detaching the button allows the switch to function exactly like a 1 button keypad, without affecting the load.  Commands to set switches still affect the state of the switch.  The LED level is only needed when detaching the button, since the switch handles it’s LED when attached.
 
5 LED On/Off state brightness
OFF level[1] Switch OFF LED brightness
ON level[1] Switch ON LED brightness
This sets the brightness of the LEDs for the switch states.  These levels are used whenever the switch is attached.

PHAST Responses

Message, data bytes Description  
1-5 Current State
10 Button Press
Keys[1] Key state bit-field
LED[1] LED output level
Switch[1] Switch state 
Attach[1] Switch attachment state 
OFF LED[1] LED brightness when switch is off.
ON LED[1]  LED brightness when switch is on.
This is the current state the entire device.  The least significant bit of Keys is button 1.  Message 10 is sent only if the physical button is pressed or released.
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT Switch  SAVEDATE  \* MERGEFORMAT 08/22/97 8:26 AM 



