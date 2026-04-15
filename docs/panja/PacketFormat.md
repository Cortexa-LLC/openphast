Incoming data:

struct PACKET_HEADER {
	USHORT Length;
	IPXADDRESS OriginAddress;
	USHORT SequenceNumber;
	USHORT AckSequenceNumber;
	BYTE unknown;
	BYTE PacketType;
	// PACKET_RECEIVED_MESSAGE
};
struct PACKET_RECEIVED_MESSAGE {
	BYTE MessageLength;
	BYTE Domain;
	BYTE Subnet;
	BYTE Node;
	//PHAST_SIMPLE_PACKET PhastSimplePacket;
};
struct PHAST_SIMPLE_PACKET {
	BYTE Flags;
	BYTE Length;
	BYTE PacketNumber;
	BYTE Priority;
	//BYTE EALength;
	//BYTE EAType;
	//BYTE EAAddress[EALength-1];
	//BYTE SystemIDLength;
	//BYTE SystemID[SystemIDLength];
	//ULONG PartialPacketOffset;
	BYTE FunctionCode;
	//BYTE FunctionData[];
};

--------------------------------------------------------------------------------------

IPX packet to 00000000:00065bbd81fc:1111 from 00000000:00609f0001ca:1111 type:04 (IPX)
0000: 00 26 00 60 9f 00 01 ca  87 76 00 00 00 02 17 1e | .&.`.... .v......
0010: 02 0f 07 14 50 05 09 50  48 41 53 54 20 50 4c 42 | ....P..P HAST PLB
0020: 2d 41 53 31 36 00                                | -AS16.

Incoming packet from the MCU with the specified address.

00 26
PACKET_HEADER.Length
Inclusive total length in big endian format.

00 60 9f 00 01 ca
PACKET_HEADER.OriginAddress
The IPX address of the MCU, or the IPX address of
the client.

87 76
PACKET_HEADER.SequenceNumber
A non-zero sequence number for use in matching
Ack's. The MCU does not respond to sequence numbers that are
zero. Those are reserved for the PACKETTYPE_CLIENT_PRESENT
messages.

00 00
PACKET_HEADER.AckSequenceNumber
Not used.

00
PACKET_HEADER.unknown
An unknown byte which is always set to zero.

02
PACKET_HEADER.PacketType
One of PACKET_TYPES.
	02 = PACKETTYPE_MESSAGE - Used to wrap Management and Device messages in
	both directions. Uses the PACKET_SEND_MESSAGE structure on
	sending from the client, and PACKET_RECEIVED_MESSAGE structure
	on receiving from the MCU.

17
PACKET_RECEIVED_MESSAGE.MessageLength
Exclusive total length of subsequent message data.

1e
PACKET_RECEIVED_MESSAGE.Domain
This is always set to PHAST_DOMAIN.

02
PACKET_RECEIVED_MESSAGE.Subnet
The subnet from which the message was received.

0f
PACKET_RECEIVED_MESSAGE.Node
The node on the subnet from which the message was received.

07
PHAST_SIMPLE_PACKET.Flags
The Phast Packet Flags as described by PHAST_PACKET_FLAGS.
	01 = PHAST_PACKET_FLAG_MANAGEMENT - If set, this is a Management
	message. If not set then this is a device-specific Application
	message.
	02 = PHAST_PACKET_FLAG_TO_MASTER - If set, this is a message to the
	master, otherwise this is a message to a device.
	04 = PHAST_PACKET_FLAG_ACK - If set, this is a reply to a previously
	sent request, otherwise it is an unsolicited message.

14
PHAST_SIMPLE_PACKET.Length
The overall inclusive length, including the Flags field.

50
PHAST_SIMPLE_PACKET.PacketNumber
The sequential packet number that is
occasionally used. The exact use of this is not known.

05
PHAST_SIMPLE_PACKET.Priority
The priority of this message. On messages sent this
field is duplicated in PACKET_SEND_MESSAGE.Priority. Various
default priorities for messages are defined by
DEFAULT_PRIORITY, DEFAULT_LOW_PRIORITY, and DEFAULT_UI_PRIORITY.

09
PHAST_SIMPLE_PACKET.FunctionCode
The specific Management or Application message that is being sent or received.
	09 = FUNCTION_CODE_GET_DEVICE_DESCRIPTION - Request textual device
	description as a NULL terminated string of characters. Some
	devices have bugs and do not terminate the string with a NULL.

50 48 41 53 54 20 50 4c 42 2d 41 53 31 36 00
Message data
	PHAST PLB-AS16 = A PLB-AS16 audio switcher device description.

--------------------------------------------------------------------------------------

IPX packet to 00000000:00065bbd81fc:1111 from 00000000:00609f0001ca:1111 type:04 (IPX)
0000: 00 29 00 60 9f 00 01 ca  87 5e 00 00 00 02 1a 1e | .).`.... .^......
0010: 01 5f 03 17 00 80 01 01  01 00 01 00 03 02 01 03 | ._...... ........
0020: 0c 00 00 01 00 2e ba 2d  00                      | .......- .

Subnet/Node = 01/5f
03 = PHAST_PACKET_FLAG_MANAGEMENT | PHAST_PACKET_FLAG_TO_MASTER
01 = FUNCTION_CODE_VERSION - Can be requested from a device. Also generated on a device reset.

struct FUNCTION_VERSION {
	USHORT PhysicalType;
	USHORT ManufactureID;
	USHORT DeviceType;
	VERSION_ID HardwareVersion;
	VERSION_ID FirmwareVersion;
	BYTE unknown;
	BYTE FrameSlot;
	IPXADDRESS NeuronID;
};

--------------------------------------------------------------------------------------

Outgoing data:

struct PACKET_SEND_MESSAGE {
	BYTE Priority;
	BYTE MessageLength;
	BYTE Domain;
	//PHAST_LINK_PACKET LinkPacket;
};

struct PHAST_LINK_PACKET {
	BYTE Type;
	BYTE Service;
	BYTE Subnet;
	//IPXADDRESS Neuron;
	//BYTE Node;
	//PHAST_SIMPLE_PACKET PhastSimplePacket;
};

IPX packet to 00000000:00609f0001ca:1111 from 00000000:00065bbd81fc:4070 type:00 (OldIPX)
0000: 00 1c 00 06 5b bd 81 fc  00 09 00 00 00 02 05 0d | ....[... ........
0010: 1e 01 03 01 6d 01 07 00  05 03 04 01             | ....m... ....

00 1c
PACKET_HEADER.Length

00 06 5b bd 81 fc
PACKET_HEADER.OriginAddress

00 09
PACKET_HEADER.SequenceNumber

00 00
PACKET_HEADER.AckSequenceNumber

00
PACKET_HEADER.unknown

02
PACKET_HEADER.PacketType
	02 = PACKETTYPE_MESSAGE

05
PACKET_SEND_MESSAGE.Priority
Normally matches PHAST_SIMPLE_PACKET.Priority field.

0d
PACKET_SEND_MESSAGE.MessageLength
Inclusive total length of subsequent message data.

1e
PACKET_SEND_MESSAGE.Domain
This must be set to PHAST_DOMAIN except when resetting the
Subnet/Node of a device, which uses ECHELON_DOMAIN.

01
PHAST_LINK_PACKET.Type
Link Message Type as defined by PHAST_LINK_MESSAGE_TYPES.
	01 = PHAST_LINK_MESSAGE_TYPE_SUBNET_NODE - Both the Subnet and Node fields are present.

03
PHAST_LINK_PACKET.Service
Link Message Service as defined by PHAST_LINK_MESSAGE_SERVICES.
	03 = PHAST_LINK_MESSAGE_SERVICE_REQUEST_RESPONSE - Requesting an ACK.

01
PHAST_LINK_PACKET.Subnet
Subnet to send to or BROADCAST_SUBNET to broadcast to all
subnets on an MCU. A Node field follows this field if the
PHAST_LINK_MESSAGE_TYPE_SUBNET_NODE bit is set in the Type
field.

6d
PHAST_LINK_PACKET.Node
Node of the device.

01
PHAST_SIMPLE_PACKET.Flags
	01 = PHAST_PACKET_FLAG_MANAGEMENT

07
PHAST_SIMPLE_PACKET.Length

00
PHAST_SIMPLE_PACKET.PacketNumber

05
PHAST_SIMPLE_PACKET.Priority

03
PHAST_SIMPLE_PACKET.FunctionCode
	03 = FUNCTION_CODE_LINK_STATE - Identify or initialize device using the
	FUNCTION_LINK_STATE structure.

struct FUNCTION_LINK_STATE {
	BYTE LinkState;
	BYTE LinkTimer;
};

04
FUNCTION_LINK_STATE.LinkState
Current device state to set as expressed by LINK_STATES.
	04 = LINK_STATE_NORMAL_READY_MODE - Normal mode for the device.
	Application messages may be sent to the h/w in this mode.

01
FUNCTION_LINK_STATE.LinkTimer
Frequency of link action in tenths of seconds. The
UNLINKED_FREQUENCY, IDENTIFY_FREQUENCY, and LINKED_FREQUENCY
are used as defaults in this field.

--------------------------------------------------------------------------------------

IPX packet to 00000000:00609f0001ca:1111 from 00000000:00065bbd81fc:4070 type:00 (OldIPX)
0000: 00 59 00 06 5b bd 81 fc  02 13 00 00 00 02 85 4a | .Y..[... .......J
0010: 1e 01 03 01 0b 00 44 00  85 08 de fd 4d 65 6e 75 | ......D. ....Menu
0020: 00 de fd 4d 75 73 69 63  00 de fd f7 f8 4b 55 4f | ...Music .....KUO
0030: 57 00 de fd 52 6f 6f 6d  20 4f 66 66 00 de fe 31 | W...Room  Off...1
0040: 31 3a 32 30 20 61 6d 00  dd fe 53 75 6e 2c 20 4e | 1:20 am. ..Sun, N
0050: 6f 76 20 33 30 74 68 00  00                      | ov 30th. .

Subnet/Node = 01/0b [DMS keypad]
00 = Non-Management message
08 = FUNCTION_CODE_DMS_TIME_TEMP_MODE
