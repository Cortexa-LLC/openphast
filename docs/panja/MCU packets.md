PHAST MCU Motorola to Echelon Packet Format

Motorola to Echelon message structure
All messages (send and receive) are prefixed by the following header information:
0xFE Start byte
Length[1] Length of message including Length byte
Function[1] Message Function Number
Data[Length - 2] Message data if any

Function Number and Data Format

Function, data bytes Description  
1 Get Date/Time
Repeat[1] Repeat date/time send every 60 seconds 
This requests the date and time from the echelon processor.  If repeat = 1 the date and time will send automatically every minute on the minute.

2 Set Date/Time
Second[1] Current second
Minute[1] Current Minute
Hour[1] Current Hour 1-24
Day[1] Day of Month 1-31
Month[1] Month 1-12
Day of week[1] Day of week 1-7
Year[1] Year 0-99 (This does compensate for leap year)
This sets the Date and Time in the Dallas timekeeper chip that the echelon controls.

3 Set microsecond interrupt
High byte[1] High byte
Low byte[1] Low byte of microsecond counter 
This message sets the microsecond interrupt.  0 = off.  Each increment is worth 6.4 microseconds, so 2 is 12.8 microseconds, 4 is 25.6 microseconds, etc.  A value of 15625 makes 1/10th of a second between interrupts.  The default at startup is OFF.

4 Set millisecond interrupt
High byte[1] High byte
Low byte[1] Low byte of millisecond counter 
This message sets the millisecond interrupt.  0 = off. Each increment adds 1 millisecond, so the range is 1 to 65,535 milliseconds.  The default is OFF.

5 Get Version Info
This requests the version information  from the echelon processor.

6 Set Reset Timer
Seconds[1] Number of seconds before reset 
This sets the amount of time to wait after communications have stopped before the echelon processor resets the motorola processor.  A value of 0 disables the reset function until the echelon is reset, or a new value is loaded.  The current default is 22 seconds.

30 Send PHAST-Link Packet
Type[1] Message type
Service[1] Message service
Subnet[1] Destination subnet
(Neuron ID[6]) If type = 2 Destination Neuron ID
(Node[1]) If type = 1 Destination Node
Message[ ] Entire Echelon message to send
This message sends a PHAST-Link packet.  Message Type (or addressing method) is: 0=unbound, 1=Subnet/Node, 2=Neuron ID, 3=Broadcast to all nodes on the Subnet.  Message Service (delivery method) is: 0=Acknowledged, 1=UnAcknowledged, 2=UnAcknowledged Repeat, 3=Request/Response. 
Destination Subnet is the target Subnet of the device.  Neuron Id is only included if type = 2, and Node is only included if type = 1.  Message is the complete PHAST-Link compliant message to send, as outlined in Protocol.doc.


PHAST Responses

Message, data bytes Description  
1-2 Date/Time
Second[1] Current second
Minute[1] Current Minute
Hour[1] Current Hour 1-24
Day[1] Day of Month 1-31
Month[1] Month 1-12
Day of week[1] Day of week 1-7
Year[1] Year 0-99 (This does compensate for leap year)
This returns the Date and Time in the Dallas timekeeper chip.

3-4,6 Set Timer
Acknowledge only.

5 Version Info
Physical Type[2] Network and transceiver type  
Manufacturer ID[2] Manufacturer Identification number 
Device ID[2] Device Identification number
Hardware Version[2] Hardware revision number  
Firmware Version[2] Firmware version number
CardFrame/Slot[2] Cardframe and slot number (cards only, 0 = not a card)
Address[6+] Unique Address of the requested node (Neuron ID)
This returns the echelon unique address, Device type, and version information, in the same format as standard PHAST-Link devices.  This is the same information the MCU reports if it were asked by another PHAST-Link Master.

30 Received PHAST-Link Packet
Subnet[1] Subnet of device that sent the packet
Node[1] Node number of the device that sent the packet
Message[ ] Entire Echelon message sent
This is a PHAST-Link packet received by the echelon, with the subnet and node number of the device that sent the packet.
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT MCU packets.doc  SAVEDATE  \* MERGEFORMAT 08/22/97 7:56 AM 



