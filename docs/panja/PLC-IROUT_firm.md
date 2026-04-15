PHAST Infra-Red Output Card Rev 3.07

PHAST Messages

Message, data bytes Description  
1 Pulse IR code
Output[1] Output generator and port
Duration[1] Output duration in hundredths of seconds
IR code[ ] IR code to transmit
Bit 0 of Output selects the generator, high on bit 1 selects output 1, bit 2-4 select output 2-4. The IR output card supports both generators operating concurrently.

2 Stop IR code
Generator[1] IR Generator number
This stops the IR generator specified. Generator can be 0 or 1. 

4 Reload Xilinx
This reloads the Xilinx with the program in EPROM, which is normally loaded at startup.


PHAST Responses

Message, data bytes Description  
1-2 IR 
Generator[1 ] IR Generator Number
This indicates which IR generator has stopped.

IR Code:
Carrier[1] Carrier, 0 = No carrier, 255 = Invert no carrier.
Data Width[1] Pulse width for each data bit
Start[1] Length of start code.
Bits Valid[1] Number of valid bits in last byte of start code (if any)
Start Code[ ] Start code data
Repeat[1] Length of repeated portion of code
Bits Valid[1] Number of valid bits in last byte of repeat code
Repeat Code[ ] Repeat code data
A carrier of 117 creates a 40kHz carrier, Data width of 79 makes a 530ms bit length.  See Eric, Aaron or Brett for a more detailed explanation.

Version Changes 

Version 3.08 - Fix for: Proceed, Linn, Marantz, some Panasonic

Version 3.10 - Fix for: Parasound, Lutron Grafik-Eye
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT sst8266  SAVEDATE  \* MERGEFORMAT 08/22/97 8:23 AM 



