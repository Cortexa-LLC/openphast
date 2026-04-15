PHAST Video Switcher Rev 3.01


PHAST To Video Switch Function IDs
________________________________________________________________
1  GET_STATE

Acknowledge Response

Data[0] Input select.  Range of inputs device provides.
1 = Inputs 1..8
 2 = Inputs 9..16
 3 = Inputs 17..24
Data[1] Signal sense state.  0 = Off, 1 = Active.
 Bit 0 = Input 1.
 Bit 1 = Input 2.
 Bit X = Input X + 1, etc…
Data[2] Button state.  0 = Pressed, 1 = Released.
Data[3] Current source for Output #1.
Data[4] Current source for Output #2.
Data[5] Current source for Output #3.
Data[6] Current source for Output #4.
Data[7] Current source for Output #5.
Data[8] Current source for Output #6.
Data[9] Current source for Output #7.
Data[10] Current source for Output #8.
Data[11] Default source for Output #1.
Data[12] Default source for Output #2.
Data[13] Default source for Output #3.
Data[14] Default source for Output #4.
Data[15] Default source for Output #5.
Data[16] Default source for Output #6.
Data[17] Default source for Output #7.
Data[18] Default source for Output #8.

0 = null, 1-24 = active, >24 = no change.








________________________________________________________________
2  SETUP

Writes configurations settings to Flash, use infrequently.

Data[0] Input select.  Determines the range of inputs device provides.
 1 = Inputs 1..8
 2 = Inputs 9..16
 3 = Inputs 17..24
Data[1] Default source for Output #1.  
Data[2] Default source for Output #2.
Data[3] Default source for Output #3.
Data[4] Default source for Output #4.
Data[5] Default source for Output #5.
Data[6] Default source for Output #6.
Data[7] Default source for Output #7.
Data[8] Default source for Output #8.

0 = null, 1-24 = active, >24 = no change.

Acknowledge Response

Same as GET_STATE command.

________________________________________________________________
3  SWITCH_MESSAGE

Data[0] Input source for Output #1.
Data[1] Input source for Output #2.
Data[2] Input source for Output #3.
Data[3] Input source for Output #4.
Data[4] Input source for Output #5.
Data[5] Input source for Output #6.
Data[6] Input source for Output #7.
Data[7] Input source for Output #8.

0 = null, 1-24 = active, >24 = no change.

Acknowledge Response

Data[0] Input select.  Range of inputs device provides.
1 = Inputs 1..8
 2 = Inputs 9..16
 3 = Inputs 17..24

Data[1] Signal sense state.
 Bit 0 = Input 1.
 Bit 1 = Input 2.
 Bit X = Input X + 1, etc…
Data[2] Button state.  0 = Pressed, 1 = Released.
Data[3] Current source for Output #1.
Data[4] Current source for Output #2.
Data[5] Current source for Output #3.
Data[6] Current source for Output #4.
Data[7] Current source for Output #5.
Data[8] Current source for Output #6.
Data[9] Current source for Output #7.
Data[10] Current source for Output #8.

0 = null, 1-24 = active, >24 = no change.


Video Switch To PHAST Function IDs
________________________________________________________________
10 SIGNAL_SENSE_UPDATE

Provides Signal Sense status.  Sent when change occurs.

Data[0] Input select.  Range of inputs device provides.
1 = Inputs 1..8
 2 = Inputs 9..16
 3 = Inputs 17..24
Data[1] Signal sense state.
 Bit 0 = Input 1.
 Bit 1 = Input 2.
 Bit X = Input X + 1, etc…
Data[2] Button state.  0 = Pressed, 1 = Released.
Data[3] Current source for Output #1.
Data[4] Current source for Output #2.
Data[5] Current source for Output #3.
Data[6] Current source for Output #4.
Data[7] Current source for Output #5.
Data[8] Current source for Output #6.
Data[9] Current source for Output #7.
Data[10] Current source for Output #8.

0 = null, 1-24 = active, >24 = no change.



________________________________________________________________
11 BUTTON_EVENT

Provides button status.  Sent when change occurs.

Data[0] Input select.  Range of inputs device provides.
1 = Inputs 1..8
 2 = Inputs 9..16
 3 = Inputs 17..24
Data[1] Signal sense state.
 Bit 0 = Input 1.
 Bit 1 = Input 2.
 Bit X = Input X + 1, etc…
Data[2] Button state.  0 = Pressed, 1 = Released.
Data[3] Current source for Output #1.
Data[4] Current source for Output #2.
Data[5] Current source for Output #3.
Data[6] Current source for Output #4.
Data[7] Current source for Output #5.
Data[8] Current source for Output #6.
Data[9] Current source for Output #7.
Data[10] Current source for Output #8.

0 = null, 1-24 = active, >24 = no change.
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst13A6  SAVEDATE  \* MERGEFORMAT 08/13/98 3:32 PM 



