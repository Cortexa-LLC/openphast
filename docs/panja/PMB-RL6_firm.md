PHAST Relay Box  Rev 3.01

PHAST Messages

Message, data bytes Description  
1 Set Relays
Relays[1] Relay and Switch bit-field

Bit 0 (LSB) Relay 1
Bit 1 Relay 2
Bit 2 Relay 3
Bit 3 Relay 4
Bit 4 Relay 5
Bit 5 Relay 6
Bit 6 Switch

1= Closed, 0 = Open.

2 Get Settings
This returns the current relay and switch state.


PHAST Responses

Message, data bytes Description  
1-2 Relay State
Relays[1] Relay bit-field
This is the current state of the relays in the same format as message 1.


PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sstE105  SAVEDATE  \* MERGEFORMAT 08/22/97 8:25 AM 



