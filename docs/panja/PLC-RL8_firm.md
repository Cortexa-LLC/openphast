PHAST Relay Card  Rev 3.01

PHAST Messages

Message, data bytes Description  
1 Set Relays
Relays[1] Relay bit-field
The Least significant bit is relay 1, MSB is relay 8.  1=ON, 0=OFF.

2 Get Settings
This returns the current relay state.


PHAST Responses

Message, data bytes Description  
1-2 Relay State
Relays[1] Relay bit-field
This is the current state of the relays in the same format as message 1.


PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sstD322  SAVEDATE  \* MERGEFORMAT 08/22/97 8:25 AM 



