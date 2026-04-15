PHAST Contact Input Box Rev 3.01

PHAST Messages

Message, data bytes Description  
1 Get Settings
This returns the current state of the contacts and identify switch.

Bit 0 (LSB) Contact 1
Bit 1 Contact 2
Bit 2 Contact 3
Bit 3 Contact 4
Bit 4 Contact 5
Bit 5 Switch 

2-1 Set Contact Detection Speed
Mode[1] If Mode byte is non-zero, fast contact detection will be  enabled (As fast a 200ns).  If Mode byte is Zero, normal   contact detection will be used.  In normal (default) mode
 noise is less of a problem.


PHAST Responses

Message, data bytes Description  
1-2 Contact State
Contacts[1] Contact input bit-field

This is the current state of the contacts and switch.  

Bit 0 (LSB) Contact 1
Bit 1 Contact 2
Bit 2 Contact 3
Bit 3 Contact 4
Bit 4 Contact 5
Bit 5 Switch.

  A 1 means the contact or switch is closed, 0 means it is open.



PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst4021  SAVEDATE  \* MERGEFORMAT 08/22/97 8:22 AM 



