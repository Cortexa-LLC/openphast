PHAST DMS Keypad Rev 3.02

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
This displays text on any capable device. Multiple lines can be separated by ‘\n’, and the entire text string must end with a null terminator.  The font byte must be first.  If no font is selected, the DMS uses the defaults set by message 40. Auto-font downsize only checks the first line; if the text does not fit, the smaller one is used. The following formatting information can be embedded in any  text string:
Center Text (horizontal) 254 (xFE)
Right Justify 253 (xFD)
Normal  250 (xFA)
Auto-Font downsize  248   (DMS only)
Word-wrap ON  247 (DMS only)
Insert indoor temperature 246 (DMS only)
Insert outdoor temperature 245 (DMS only)
Insert hour  244 (DMS only)
Insert minute  243 (DMS only)
Use small font  221 (DMS only)
Use Large font  222 (DMS only)
Use downloaded small font 223 (DMS only)
Use downloaded Large font 224 (DMS only)
The DMS does not support reverse video at this time..

*8 Go to Time/Temp mode
StatusText[ ] Status line text
This puts the keypad into time/temperature mode, and displays the text on the status line.  If UseInternal (message 40) is zero, the status text is used to replace the time/temp screen.

9 Fill Screen
Pattern[1] Fill Pattern
This fills the screen with the Pattern sent.  A pattern of 0 clears the screen, 85 does thin stripes, 15 does thick stripes, and 255 fills the screen black.  It is not necessary to clear the screen before any display related message.

16 Write Memory
Address[2] Memory start address
Data[ ] Data to write to memory
This writes to memory on the keypad, starting at the start address.  
*NOTE:  See section on memory formats below for details on how memory needs to be organized for lists, fonts and icons.

18 End List Mode
This clears the screen and returns to time/temp mode.

21 Go to List Mode
List ID[2] ID of this list
List Address[2] Address of List in memory
Font Address[2] Address of font to use (not used)
ID[2] ID of selected item in list, 0 = First.
Ignore[2] Top/left ID; Not used.
List Mode Font[1] Font Char for List mode.  0 = Use defaults
Center/Justify[1] Center or justify char for List mode.  0 = Left justify
Wordwrap[1] Wordwrap char for List mode. 0 = don’t wrap.
Autofont[1] Autofont char for List mode. 0 = don’t autofont.
This puts the keypad into list mode using the selected list and font.  The list must already be in the memory location pointed to by List Address.  The list mode font, Center/Justify, wordwrap and autofont settings override the defaults set in message 40, provided that the Font byte is non-zero.

25 Go to Bargraph Mode
Bargraph ID[2] ID of this bargraph
Bargraph[1] 1=Bargraph mode, 0=Slider mode (not supported)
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
Value[2] Initial value
Min[2] Minumum value
Max[2] Maximum value
Increment[2] Increment 
Title[ ] Null terminated title for screen
Bottom Text[ ] Null terminated screen bottom text
This allows the user to change any value from the keypad, with limits between the min and max value, signed!  The title and bottom text both need null terminators in all cases. 

37 Set Temperature
Setpoint[1] Current Set point
Title[ ] Null terminated title for change temp screen
This message puts the keypad into temperature set-point change mode, which allows the user to change the thermostat setpoint while viewing the current and outside temperatures.

40 Setup Keypad  (Default = {30, 255, 80, 1, 0, 20})
EL time[1] EL LCD Backlight timeout.  Default = 30 Seconds
UseInternal[1] 1 = Use internal time/temp screen
MicGain[1] Microphone Gain.  Default = 80.
Temp Format[1] Temperature Format: 0=OFF, 1=Fahrenheit, 2=Celsius
Menu Timeout[2] Seconds until menu goes away with no keystrokes.
List Mode Font[1] Font Char for List mode. 
Center/Justify[1] Center or justify char for List mode.  0 = Left justify
Wordwrap[1] Wordwrap char for List mode. 0 = don’t wrap.
Autofont[1] Autofont char for List mode. 0 = don’t autofont.
Other Modes Font[1] Font Char for all other modes.
Center/Justify[1] Center or justify char for List mode.  0 = Left justify
Wordwrap[1] Wordwrap char for List mode. 0 = don’t wrap.
Autofont[1] Autofont char for List mode. 0 = don’t autofont.
Font3[2] Font address for FONT3 (223) Second small font
Font4[2] Font address for FONT4 (224) Second large font
Ignore[1] This byte is set to 0 at reset.
This sets the operational parameters of the keypad. EL Time is the number of seconds the EL backlighting remains on after a button is pressed or a display message is received.  A value of 0 in EL time turns the EL off forever.  MicGain is the gain level for the microphone (only needed if intercom keypad is used).  Temp format selects the format to display temperature: 0=no display. Menu timeout ends menu mode after no key has been pressed for this many seconds; 0 = do not timeout.  The first four formatting bytes apply to list mode only - Use the values specified in message 6 for Font, Autofont, Wordwrap, Center and Right justify.  The second four bytes apply to Display Text (message 6), and all titled bargraphs and setpoint change screens.  If a font is selected in the first byte of any message containing text, the defaults will be ignored.  This message also defines the font addresses for downloaded fonts #3 and #4.  If autofont is selected with font4, the font will be downsized to font3.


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

10  Key Pressed
Key1[1] Bitfield keys 1-8, LSB is button 1.
Key2[1] LSB is button 9.  1=Pressed, 0=Released
This is the current state of the buttons.

16 Write Memory
Address[2] Next available memory address
This returns the next free memory address after the current memory has been written.

18 END List/Menu/Icon Mode
Key[1] Key pressed
ID[2] ID of selected menu item when enter was pressed.
Sel[2] Number of selected item in list.
ListID[2] ID of this list or menu.
Lastkey[1] Last key pressed bitfield
This returns the ID and number of the selected list item.  This message is returned for List, and Menu modes (messages 17, and 21), after the user has made a selection.

25 End Bargraph mode
Key[1] Key pressed
Value[2] Current Value 
ID[2] ID of bargraph
This returns the current/final value selected by the user.  ID is the ID of the bargraph.

28 Set Time
Press[1] 1=press, 0=release, 3=acknowledge
Hour[1] New Hour
Minute[1] New Minute 
This returns the new time settings the user has set. 

29 Set Anything
Press[1] 1=press, 0=release, 3=acknowledge
Value[2] New value
This returns the new value from the keypad. 

30-31 Drawing Default Settings
This returns the keypad drawing settings in the same format as message 30.

37 Temperature Set Point
Press[1]  1=press, 0=release, 3=acknowledge
Setpoint[1] Final setpoint after modification
This returns the new setpoint after the user has changed it.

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

Icon List  (Not used on the DMS - Icons = Font characters)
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
 FILENAME  \* MERGEFORMAT DMSkey  SAVEDATE  \* MERGEFORMAT 08/22/97 8:23 AM 



