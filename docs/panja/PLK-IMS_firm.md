PHAST IMS 7 Key Keypad Rev 3.12

PHAST Messages

Message, data bytes Description  
1 LED
LED[1] LED brightness
This sets the LED to the brightness level specified.  0=On full, 255 = Off.

2 Get key/LED state
This gets the current state of the LED and keys.

3 Backlight
EL[1] EL backlight control
0 turns the EL off, 1 turns it on using the internal timeout, and any higher number turns the backlight on for that number of seconds.

4 Get Temperature
This returns the current temperature sensed by the keypad.

6 Display Information 
ASCII Text[ ] Text string to display 
This displays text on any capable device.  Multiple lines are separated by null terminators, and a null should be supplied for each line (IMS = 4).  A null with no text clears the line.  The first byte of each line can contain formatting information:
Reverse  255 (xFF)
Center Text (horizontal) 254 (xFE)
Right Justify 253 (xFD)
Center and Reverse 252 (xFC)
Right Justify and reverse 251 (xFB)
Normal  250 (xFA)

8 Go to Time/Temp mode
StatusText[ ] Status line text
This puts the keypad into time/temperature mode, and displays the text on the status line.

9 Fill Screen
Pattern[1] Fill Pattern
This fills the screen with the Pattern sent.  A pattern of 0 clears the screen, 85 does thin stripes, 15 does thick stripes, and 255 fills the screen black.

11-14 Write to display pages 0-3
PageData[120] Data to fill page with
These messages write to an entire display line in graphics mode, where each byte of data is displayed as 8 vertical pixels, LSB on top, left to right.  Message 11 writes page 0, message 14 writes page 3.

16 Write Memory
Address[2] Memory start address
Data[ ] Data to write to memory
This writes to memory on the keypad, starting at the start address.  
*NOTE:  See section on memory formats below for details on how memory needs to be organized for lists, fonts and icons.

18 End List Mode
This clears the screen and returns to time/temp mode.

19 Spit Text Line
Font[2] Font to use for this text
Page[1] Page (0-3) to display text on
Center[1] 1=Center text, 0=left justify.
Text[ ] Null terminated ASCII text to display
This writes a line of text using the font, page and centering options included.

17 Go to List Mode
List ID[2] ID of this list
List Address[2] Address of List in memory
Font Address[2] Address of font to use
ID[2] ID of selected item in list, 0 = First.
This puts the keypad into list mode using the selected list and font.  The list must already be in the memory location pointed to by List Address.

21 Go to Menu Mode
Menu ID[2] ID of this menu
List Address[2] Address of List in memory
Font Address[2] Address of font to use
ID[2] ID of selected item in list, 0 = First.
Title[ ]  Null terminated title
This puts the keypad into menu mode using the selected list and font.  The list must already be in the memory location pointed to by List Address.  Menu mode is the same as list mode, but it has a title at the top.

24 Go to Icon List Mode
Icon List ID[2] ID of this icon list
List Address[2] Address of List in memory
Icon Address[2] Address of Icon font
Font Address[2] Address of font to use
ID[2] ID of selected item in list, 0 = First.
Title[ ]  Null terminated title
This puts the keypad into ICON list mode using the selected list and font.  The icon list, font and icon font must already be in the correct memory locations. 

25 Go to Bargraph/Slider Mode
Bargraph ID[2] ID of this bargraph
Bargraph[1] 1=Bargraph mode, 0=Slider mode
Font Address[2] Address of font to use
Lower Limit[2] Low Limit of graph
High Limit[2] High Limit of graph
Start Value[2] Initial Value 
Increment[2] Increment of change at each keypress
Title[ ]  Null terminated title
This puts the keypad into Bargraph or Slider mode.  The start value, lower and upper limits must be divisible by the increment.

28 Set Time
Hour[1] Initial Hour
Minute[1] Initial Minute 
Title[ ] Text Title - null terminated
This message puts the keypad into time change mode, which allows the user to change a time setting. 

29 Set Anything
Value[1] Initial value
Min[1] Minumum value
Max[1] Maximum value
Icon[1] Icon to follow value (255 = none)
Title[ ] Null terminated title for screen
This allows the user to change any value from the keypad, with limits between 0 and 255.  An icon is optional, 255 will display none. 

37 Set Temperature
Setpoint[1] Current Set point
Title[ ] Null terminated title for change temp screen
This message puts the keypad into temperature set-point change mode, which allows the user to change the thermostat setpoint while viewing the current and outside temperatures.

38 Set Contrast
This puts the keypad into the Contrast bargraph menu, allowing the user to adjust the contrast on the keypad LCD screen.

39 Set Microphone Level
This puts the keypad into the Mic-Level bargraph menu, allowing the user to adjust the keypad’s microphone level (if installed).

40 Setup Keypad
4, 32, 2, 36, 24, 30, 9, 50, 1, 0, 0, 1, 0xF4,  0, 10
Key Up[1] Menu Up key.  Default = 4
Key Down[1]  Menu Down key.  Default = 32
Key Enter[1]  Menu Enter key.  Default = 2
Key Contrast[1] Contrast adjustment key-combination.  Default = 36
Key MicLevel[1] Mic-Level key-combination.  Default = 24.
EL time[1] EL LCD Backlight timeout.  Default = 30 Seconds
Temp[1] Temperature Compensation key-combo.  Default = 9.
Mic[1] Microphone Gain.  Default = 50.
Temp Format[1] Temperature Format: 0=OFF, 1=Fahrenheit, 2=Celsius
Dfont[2] Default Font (=0)
Dicon[2] Default Icon/Number list (=702)
Menu Timeout[2] Seconds until menu goes away with no keystrokes.
This sets the operational parameters of the keypad.  Key Up/Down/Enter are the bits corresponding to the buttons used for each menu function. Contrast, temperature and Mic Level are key combinations to access those internal menus.  EL Time is the number of seconds the EL backlighting remains on after a button is pressed or a display message is received.  Mic is the gain level for the microphone (only needed if intercom keypad is used).  Temp format selects the format to display temperature: 0=no display.  Dfont is the default font, and Dicon is the default icon list.  Menu timeout ends menu mode after no key has been pressed for this many seconds.

41 Get Keypad Settings
This returns the setup in the same format as message 40.

 PHAST Responses

Message, data bytes Description  
1-2 Current LED/Button State
Keys[1] Key state bit-field, 1 = pressed.
LED[1] LED Brightness.
This represents the current state of the buttons and LED on the keypad.

3 Backlight
Acknowledge only.

4,5 Temperature
Temperature[2] Current temp in ½ degrees C.
Compensate[1] Compensation factor used in keypad
This returns the current temperature as read by the keypad.  To get the compensated temperature in fahrenheit as displayed on the keypad, use the formula:   (temp*9/10) + comp.

6  Display Screen
Acknowledge only.

16 Write Memory
Address[2] Next available memory address
This returns the next free memory address after the current memory has been written.

18 END List/Menu/Icon Mode
Key[1] Key pressed
ID[2] ID of selected menu item when enter was pressed.
Sel[2] Number of selected item in list.
This returns the ID and number of the selected list item.  This message is returned for List, Menu, and Icon modes (messages 17, 21, and 24), after the user has made a selection.

25 End Bargraph/Slider mode
Key[1] Key pressed
Value[2] Current Value 
This returns the current/final value selected by the user.

28 Set Time
Press[1] 1=press, 3=acknowledge
Hour[1] New Hour
Minute[1] New Minute 
This returns the new time settings the user has set. 

29 Set Anything
Press[1] 1=press, 3=acknowledge
Value[1] New value
This returns the new value from the keypad. 

37 Temperature Set Point
Setpoint[1] Final setpoint after modification
This returns the new setpoint after the user has changed it.

38 Contrast
Contrast[1] New contrast setting
This returns the new contrast setting after user modification.
 
39 Mic Level
Mic Level[1] New Mic Level
This returns the new Mic Level after the user has changed it.

40-41 Keypad Settings
This returns the keypad settings in the same format as message 40.


 Memory Formats

Font / Icon Font
Length[1] Number of characters in font
Bits High[1] Font character height (8 or 16 bits)
--------------------------------------------------------------------------------------------------------
Char Pointer[2] Offset from 0 (length) to character
Char Pointer[2]… One Char Pointer for each char (Length Chars)
--------------------------------------------------------------------------------------------------------
Char Length[1] Length of this char
Font Data[ ] Data for this font character (top line first if 16 high)
Char Length[1]… This repeats for Length characters

The Length defines the number of characters in the font, as well as how many (minimum) Char pointers and Char Length/Data blocks are in the font.  Currently only 8 and 16 bit high characters are defined.  Char pointer(n) points to the Char Length of the nth character in bytes.  The font data is each vertical byte (LSB on top) left to right, then the second row left to right (if 16 bit high font.)

List
Length[2] Number of items in list
--------------------------------------------------------------------------------------------------------
ID[2] ID for the first List Item
ID[2]… ID for next item (Length IDs)
--------------------------------------------------------------------------------------------------------
List Item Text[ ] Null terminated text for first list item.
List Item Text[ ]… Null terminated text for next item(s)

The length determines the number of items in the list, with exactly 1 ID for each item, and 1 null terminated text string for each list item.

Icon List
Length[2] Number of items in list
--------------------------------------------------------------------------------------------------------
ID[2] ID for the first List Item
ID[2]… ID for next item (Length IDs)
--------------------------------------------------------------------------------------------------------
Icon[1] Icon to display for first item
List Item Text[ ] Null terminated text for first list item.
Icon[1]… Icon for next item

The length determines the number of items in the list, with exactly 1 ID for each item, and 1 Icon followed by a null terminated text string for each list item.
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT 7Keypad  SAVEDATE  \* MERGEFORMAT 08/22/97 8:20 AM 



