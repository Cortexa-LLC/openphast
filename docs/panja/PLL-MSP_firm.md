PHAST MSP Keypad Rev 3.01 

PHAST Messages

Message, data bytes Description  
1 Set button LEDs 
LED[4] bitfields for button LEDs 
Byte 1 is the first 8 buttons, Byte 2 is the next eight buttons.  The LSB corresponds to the top left button, the next bit is the LED just below it.  
0 = Off, 1 = On.

2 Get State
This returns the state of all buttons, and LEDs.

3 Set Bargraph 1
LED[1]
This sets the bargraph 1 LED matrix, LSB is the leftmost LED, MSB is the rightmost LED. 0 = Off, 1= On.

4 Set Bargraph 2
LED[1]
This sets the bargraph 2 LED matrix, LSB is the leftmost LED, MSB is the rightmost LED. 0 = Off, 1= On.

5 Set Bargraph 3
LED[1]
This sets the bargraph 3 LED matrix, LSB is the leftmost LED, MSB is the rightmost LED. 0 = Off, 1= On.

6 Setup Keypad
Button LED [4] Button LED settings.
Bargraph LEDs [3] Bargraph LED settings.
LED brightness [1] LED brightness control.
EL timeout [1]  Future EL timeout setting.
This message allows you to initialize the keypad with one message.  The first 4 bytes set the button LED matrix, in the same format as message 1.  The next 3 bargraph settings initialize the bargraph displays.  The LED brightness setting adjusts the ‘ON’ brightness of all the LEDs and bargraphs together.  0 = Dim, 255 = bright.  The EL timeout is reserved for future use, we may attempt to EL backlight the MSP.




PHAST Responses

Message, data bytes Description  
1-6 Current State
10 Button Press
Keys [4] Key state bit-field
Button LED [4] Button LED settings.
Bargraph LEDs [3] Bargraph LED settings.
LED brightness [1] LED brightness control.
EL timeout [1]  Future EL timeout setting.
This is the current state the entire device.  The least significant bit of Keys is button 1(top Leftmost), the next bit is button 2 (below button 1).  Message 10 is only sent if a button was pressed or released.

PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT MSP  SAVEDATE  \* MERGEFORMAT 06/15/98 6:42 PM 



