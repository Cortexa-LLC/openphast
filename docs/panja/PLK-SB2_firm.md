PHAST 1 and 2 Button Keypad Rev 3.01 

PHAST Messages

Message, data bytes Description  
1 Set LEDs 
LED[2] LED light level 
Byte 1 is LED 1, Byte 2 is LED 2 (if 2 button.)  0 = Off, 255 = On Full.

2 Get State
This returns the state of all buttons, and LEDs.

4 Set LED 1
LED[1]
This sets the brightness of LED 1, 0 = Off, 255 = On Full.

5 Set LED 2 (2 button only)
LED[1]
This sets the brightness of LED 2, 0 = Off, 255 = On Full.


PHAST Responses

Message, data bytes Description  
1-5 Current State
10 Button Press
Keys[1] Key state bit-field
LED[2] LED output level
This is the current state the entire device.  The least significant bit of Keys is button 1, the next bit is button 2 (if 2 button).  Message 10 is only sent if a button was pressed.

PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT 1and2 Button  SAVEDATE  \* MERGEFORMAT 08/22/97 8:00 AM 



