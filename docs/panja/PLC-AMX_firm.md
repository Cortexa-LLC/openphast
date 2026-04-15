AMX Master Card  Rev 3.02

PHAST Messages

Message, data bytes Description  
1 Send Data
Data[ ] Data to send 
The data can be any data up to 80 bytes long, in standard AX-Link format.

2 Set Register
Register[1] Uart Register 0 - 7.
Data[1] New Value to load
This sets the designated uart register to the new value.

3 Get Settings
This causes the modem to return the current register settings.  See response 3.

5 Setup Communication parameters
Timeout[1] Milliseconds of quiet before sending a packet
This sets the AMX card uart parameters of operation.  Timeout sends a packet (if one or more bytes were received) after the specified number of milliseconds even if the AMX packet was incomplete.  A timeout of 0 disables the feature.

6 Setup AMX Command Lengths
Lengths[x] Length of each AMX command.
This tells the AMX card what length to expect for each AMX command. The default lengths are coded for AMX commands 1 - 15.  Although these are not absolutely necessary, they do speed up AMX card operation significantly.  A length of 0 signifies a variable length command with the actual data length in the 4th byte.  Length[0] is ignored, but required; Set to 1.

7 Get AMX Command Lengths
This gets the AMX command lengths as currently loaded in the AMX card. The default lengths are coded for AMX commands 1 - 15.  










PHAST Responses

Message, data bytes Description  
2-3, 5 Register Settings
Register[6] Uart Registers 0, 1, 3, 5, 6, 7.
Timeout[1] Milliseconds to send a packet (if not complete)
This returns the current settings of the AMX card.

4 Received Data
Data[ ] Data received through AMX Card.
This contains any received data from AX-Link.

6, 7 Get AMX Command Lengths
Lengths[x] Length of each AMX command.
This gets the AMX command lengths as currently loaded in the AMX card. The default lengths are coded for AMX commands 1 - 15.  See message 6 for a description of length format.



PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT AMX  SAVEDATE  \* MERGEFORMAT 08/22/97 8:21 AM 



