PHAST Protocol Overview - Version 3.0

PHAST Packet Structure

Byte Description  
Flags[1] Message Flags
Length[L] Message Length L=1:Small packet, L=2:Large packet
Packet Number[L] Packet Number
Priority[1] Message Priority
{E.A. Length}[1] {Optional} Extended Address Length (Flags & 0x10)
{E.A. Type}[1] Extended Address Type
{E.A. Address}[EAL-1] Extended Address
{System ID Length}[1] {Optional} System ID Length (Flags & 0x20).
{System ID}[SIL] System ID 
{Partial Packet ID}[L] {Optional} Partial Packet ID (Flags & 0x40)
{Part. Packet Offset}[4] Partial Packet byte offset
Function code[1] Function code 
Function data[ ] Data for this function

Definition of Flags bits:
 0x01 0 = Application, 1 = Management message 
 0x02 0 = To Device, 1 = To Master
 0x04 1 = packet acknowledgement, 0 = Unsolicited message.
 0x08 1 = OOPS - Out of Order Packet Sent, resend.
 0x10 1 = Extended addressing information is present.
 0x20 1 = System ID information is present.
 0x40 1 = Partial packet.
 0x80 1 = Large packet.  (greater than 256 bytes long.)

The message length is 1 byte, or 2 bytes long if the Large Packet Flag is set.  Packet number is also 1 or 2 bytes depending on the Large Packet Flag.  Packet Number is returned with the acknowledgement of the message, Unless packet streaming is active, when only the out-of-order packet number or the last packet was sent.  Priority 1 is high, 255 is low, 128 is normal.  

The optional extended addressing is present when Flags bit 0x10 is set.  Length tells the length of the extended address and type.  The Type byte tells the router what kind of address information is contained in the extended address.

The optional System ID fields are present only if Flags bit 0x20 is set.  Length is the length of the system ID, which follows.

The optional Partial packet ID is the sequential packet number for a multiple packet message, and is only present when Flags & 0x40 is set.  Partial packet offset is the byte offset of the data for re-assembly.

Function Code is the numeric function number (device specific for application messages) to which the function data applies.  Function data is the data of the message.
 


PHAST Messages - Echelon packet Extended Address Format

Message, data bytes Description  
E.A. Length[1] Extended Address Length = 7
E.A. Type[1] Extended Address Type 0x01 = Echelon message
Neuron ID[6] Neuron ID    (NID=000000:  Broadcast)

Echelon parameters are handled by the Echelon Master.  Current parameters for PHAST-Link devices are as follows:

Message code is 30 for PHAST messages.
Message Type (or addressing method) is: 0=unbound, 1=Subnet/Node, 2=Neuron ID, 3=Broadcast to all nodes on the Subnet.  
Message Service (delivery method) is: 0=Acknowledged, 1=UnAcknowledged, 2=UnAcknowledged Repeat, 3=Request/Response. 
Destination Subnet is the target Subnet of the device. 



PHAST Management  Messages

Message, data bytes Description  
1 Version 
This requests version, Device type and addressing  information from the device.

2 Network Heartbeat  
Heartbeat Timing[1] Tenths of seconds between heartbeats  
Month[1] Current Date: Month 1-12
Day[1] Day 1-31
Year[2] Year
Hour[1] Current Time:  Hour 1-24
Minute[1] Minute
Second[1] Seconds
Day of Week[1] 0=Mon, 1=Tues…  
Outside Temp[1] Outside Temperature (if available)
Text Date String[ ] Date text
This message is sent periodically to update date, time and other global information in each device. The outside temperature is a signed quantity, 0 = do not display.  There is never a response to this message.  Heartbeat timing tells the devices when to expect the next heartbeat, for control of the link light.

3 Link State
Link State[1] New Link State 
Link Timer[1] Frequency of Link action in tenths of seconds
This message sets the Link state of the device.  Allowed states are:
 0 Not Linked - Default Timer = 20
 2 Identify mode - Default Timer = 4
 4 Normal ready mode - Timer = 1
State 0 causes the device to broadcast a version message every 2 seconds, until the link state is changed.  State 0 is the initial state after reset, and the device will not respond to application messages while in state 0.  State 2 is used for identify mode, and causes lights to flash on the device.  A device must be in state 4 (Normal mode)  to operate and send messages normally.

4 ID Mode Button Press 
Incoming message only - unsolicited.
 
5 Display Information 
ASCII Text[ ] Text string to display 
This displays text on any capable device.  Multiple lines are separated by null terminators, and a null should be supplied for each line (IMS = 4).  A null with no text clears the line.  The first byte of each line can contain formatting information:
Reverse  255 (xFF)
Center Text (horizontal) 254 (xFE)
Right Justify 253 (xFD)
Center and Reverse 252 (xFC)
Right Justify and reverse 251 (xFB)
Normal  250 (xFA)

6 Set System ID 
ID Length[1] System ID Length
System ID[ ] System ID number
System Name[ ] ASCII Text system name null terminated
This is used when multiple logical systems reside on the same physical network.  When ID Length is set to 0, system ID is not used; otherwise all messages include the system ID number.

7 Get System ID 
This causes the device to report its system ID.

8 Get Handshake information 
This requests detailed information on the device capabilities for network optimization.

9 Text device description  
This requests a textual device description of the device.  This may be handy for displaying new devices even if the software has no driver.

10 Report error status 
This requests the current error status from the device
 
11 Transmit Parameters
Retry[1] Number of retries per send 0-15
TX timer[1] Transmit timer 0-15
This adjusts the send parameters for the device. 

PHAST Management  Responses

Message, data bytes Description  
1 Version 
Physical Type[2] Network and transceiver type  
Manufacturer ID[2] Manufacturer Identification number  
Device ID[2] Device Identification number
Hardware Version[2] Hardware revision number 
Firmware Version[2] Firmware version number
CardFrame/Slot[2] Cardframe and slot number (cards only, 0 = not a card)
Address[6+] Unique Address of the requested node (Neuron ID)
This returns the unique address, Device type, and version information.  Physical Type describes the network medium and transceiver, which simplifies decoding of the address.  Physical Type Table:
 0x0101 Echelon device with 491 transceiver @ 625Kbps.
 0x0201 Ethernet device with 10-base-T transceiver @ 10Mbps.

The Manufacturer ID identifies the device manufacturer, and Device ID refers to that manufacturers device number.  Hardware version is the rev of the hardware device.  Firmware version is the current version of firmware on the device.  Cardframe is the number of the cardframe, and Cardslot is the slot number containing the device.  Address is the unique network address of the device.  For Neuron devices this is the Neuron ID, For ethernet devices this is the burned-in ethernet address.


2 Network Heartbeat
No response.

3 Link State
Acknowledge only.

4 ID Mode button press
This signifies that a button was pressed on a device while in Identify mode. 

5 Display Information 
Acknowledge only.

6 Set System ID 
7 Get System ID
ID Length[1] System ID Length
System ID[ ] System ID number
System Name[ ] ASCII Text system name null terminated
This is used when multiple logical systems reside on the same physical network.  When ID Length is set to 0, system ID is not used.  Current Echelon devices do not support multiple systems, although the Master should.

8 Get Handshake information 
Flags[1] Communication flags
Max packets[2] Maximum number of packet buffers
Max Packet size[2] Maximum packet length
Total buffer bytes[4]  Total bytes in buffer for packets
This returns detailed information on the device communication capabilities. Flags define the ability of the device to handle advanced networking features.  
Definition of Flags bits:
 0x01 Management message (must be one).
 0x02 Master - can control other devices on the network.
 0x04 Supports NOPs (packet acknowledgement). (m/b 1)
 0x08 Supports packet streaming (Out of Order Packets)
 0x10 Extended addressing information. (Can Route/Bridge)
 0x20 System ID (Can support multiple systems on 1 network)
 0x40 Supports partial packets.
 0x80 Supports Large packets (greater than 256 bytes long.)
Max packets tells how many packets the device buffers can hold simultaneously.  Max size defines the maximum packet length the device can hold.  Total buffer size tells how many bytes of buffer space are available on the device.

9 Text device description  
Device Name[ ] ASCII text device name or model number
This is an ASCII  text device description, null terminated.  This may be useful for displaying new devices even if the software has no associated driver.

10  Device Error  
Severity[1] Error severity 
Error Text[ ] ASCII Text error message null terminated
Severity can be any number from 0-255.  0 means the device is fully functional (device recovered), 255 is really bad.  The error message is sent as ASCII text.

11 Transmit Parameters
Acknowledge only.

CONFIDENTIAL    ©1996,1998 PHAST Corporation

PAGE  


PAGE  6
 FILENAME  \* MERGEFORMAT Protocol.doc  SAVEDATE  \* MERGEFORMAT 08/22/97 7:55 AM



