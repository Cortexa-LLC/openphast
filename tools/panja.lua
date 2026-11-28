-- =============================================================================
-- tools/panja.lua
-- Wireshark Lua dissector for the Panja PHAST protocol over IPX.
--
-- Derived from src/panja/packet.h, src/panja/device_types.h, and
-- premise/panja/PanjaDriver.h (authoritative wire values).
--
-- INSTALL
-- -------
-- Copy this file to your Wireshark personal plugins directory, then restart
-- Wireshark (or use Analyze > Reload Lua Plugins):
--
--   macOS:   $HOME/.config/wireshark/plugins/     (or Help > About > Folders)
--   Linux:   $HOME/.local/lib/wireshark/plugins/
--   Windows: %APPDATA%\Wireshark\plugins\
--
-- The dissector registers on these IPX sockets:
--   0x1111  MCU destination socket  (client → MCU commands, broadcasts)
--   0x4C90  example Landmark client socket  (MCU → client events)
--   0x4070–0x407F  panja-bridge client port range
--
-- DISPLAY FILTER QUICK REFERENCE
-- --------------------------------
-- After install, all fields below work in the Wireshark filter bar:
--
--   panja                                    All Panja packets
--   panja.hdr.packet_type == 0x01            CLIENT_PRESENT broadcasts
--   panja.hdr.packet_type == 0x02            LINK / device events (MCU→client)
--   panja.hdr.packet_type == 0x03            MCU_PRESENT broadcasts
--   panja.hdr.packet_type == 0x05            MCU_ACK heartbeats from MCU
--   panja.hdr.packet_type == 0x08            DEVICE_OFFLINE notifications
--   panja.hdr.packet_type == 0x10            MCU_LINK_STATE updates
--   panja.recv.subnet == 1                   Inbound events from subnet 1 devices
--   panja.recv.subnet == 1 and panja.recv.node == 14   Master KP (s=1/n=14)
--   panja.recv.subnet == 1 and panja.recv.node == 72   Entry KP  (s=1/n=72)
--   panja.recv.subnet == 2 and panja.recv.node == 79   Kitchen KP (s=2/n=79)
--   panja.msg.fc == 0x0a                     Key-press events (IMS/DMS)
--   panja.msg.fc == 0x0b                     Level-change events (MLC)
--   panja.msg.fc == 0x01                     Version/announce packets
--   panja.msg.fc == 0x02                     Network heartbeat packets
--
-- RAW FILTERS (no dissector needed)
-- -----------------------------------
--   ipx.dst.socket == 0x1111              Client → MCU
--   ipx.src.socket == 0x1111              MCU → client
--   ipx.dst.socket == 0x1111 or ipx.src.socket == 0x1111   All Panja
--   eth.src[0:3] == 00:60:9f              Frames from MCU (Panja OUI)
--
-- CAPTURE FILTER (tcpdump / Wireshark capture dialog)
-- -----------------------------------------------------
--   ipx                                   All IPX traffic
--   ether src 00:60:9f:xx:xx:xx           One MCU only (substitute its MAC)
-- =============================================================================

local panja = Proto("panja", "Panja PHAST Protocol")

-- ---------------------------------------------------------------------------
-- PacketType enum (wire values from premise/panja/PanjaDriver.h)
-- ---------------------------------------------------------------------------
local PKT_TYPE = {
    [0x01] = "CLIENT_PRESENT",   -- PACKETTYPE_CLIENT_PRESENT
    [0x02] = "LINK",             -- PACKETTYPE_MESSAGE  (device events + management)
    [0x03] = "MCU_PRESENT",      -- PACKETTYPE_MCU_PRESENT
    [0x05] = "MCU_ACK",          -- PACKETTYPE_MCU_ACK
    [0x08] = "DEVICE_OFFLINE",   -- PACKETTYPE_MCU_DEVICE_OFFLINE
    [0x0f] = "LINK_RESET",       -- PACKETTYPE_LINK
    [0x10] = "MCU_LINK_STATE",   -- PACKETTYPE_MCU_LINK_STATE
}

-- Wire device type names (kWireDeviceType namespace, device_types.h)
local WIRE_DEV = {
    [2]  = "AS16",
    [3]  = "IMS",
    [5]  = "RL8",
    [16] = "SB1",
    [17] = "SB2",
    [20] = "DMS",
    [23] = "AS8",
    [27] = "RL6",
    [35] = "MLC",
}

-- LINK function code names (device-type specific; most common listed)
local LINK_FC = {
    [0x01] = "GET_STATUS",
    [0x02] = "GET_KEY_STATE",
    [0x04] = "LED",
    [0x05] = "REMOTE_PRESS",
    [0x06] = "GOTO_LEVEL",
    [0x0a] = "KEY_STATE",     -- IMS/DMS key event (inbound)
    [0x0b] = "LEVEL_STATUS",  -- MLC level event (inbound)
    [0x12] = "MENU_STATE",    -- DMS menu state (inbound)
}

-- Management function codes (FunctionCodeManagement, device_types.h)
local MGMT_FC = {
    [0x01] = "VERSION",
    [0x02] = "HEARTBEAT",
    [0x03] = "LINK_STATE",
    [0x04] = "SET_ADDRESS",
    [0x06] = "HANDSHAKE",
    [0x07] = "DEVICE_DESC",
    [0x0a] = "ERROR_STATUS",
    [0x0b] = "TRANSMIT_PARAMS",
}

-- ---------------------------------------------------------------------------
-- Field declarations
-- ---------------------------------------------------------------------------

-- PacketHeader (14 bytes, all packet types)
local pf_hdr_length   = ProtoField.uint16("panja.hdr.length",       "Length",        base.DEC)
local pf_hdr_origin   = ProtoField.bytes ("panja.hdr.origin",        "Origin Address")
local pf_hdr_seq      = ProtoField.uint16("panja.hdr.seq",           "Sequence",      base.DEC)
local pf_hdr_ack_seq  = ProtoField.uint16("panja.hdr.ack_seq",       "Ack Sequence",  base.DEC)
local pf_hdr_pkt_type = ProtoField.uint8 ("panja.hdr.packet_type",   "Packet Type",   base.HEX, PKT_TYPE)

-- LINK body (inbound MCU→client): PacketReceivedMessage(4) + PhastSimplePacket(5) + extra(5) + data
-- PacketReceivedMessage: MessageLength(1) Domain(1) Subnet(1) Node(1)
local pf_recv_msglen  = ProtoField.uint8 ("panja.recv.msg_length",   "Msg Length",    base.DEC)
local pf_recv_domain  = ProtoField.uint8 ("panja.recv.domain",       "Domain",        base.HEX)
local pf_recv_subnet  = ProtoField.uint8 ("panja.recv.subnet",       "Src Subnet",    base.DEC)
local pf_recv_node    = ProtoField.uint8 ("panja.recv.node",         "Src Node",      base.DEC)

-- LINK body (outbound client→MCU): PacketSendMessage(3) + PhastLinkPacket(3) + PhastSimplePacket(5) + data
local pf_lp_type      = ProtoField.uint8 ("panja.link.lp_type",      "LP Type",       base.HEX)
local pf_lp_service   = ProtoField.uint8 ("panja.link.lp_service",   "LP Service",    base.HEX)
local pf_lp_subnet    = ProtoField.uint8 ("panja.link.lp_subnet",    "LP Subnet",     base.DEC)
local pf_msg_priority = ProtoField.uint8 ("panja.msg.priority",      "Priority",      base.DEC)
local pf_msg_length   = ProtoField.uint8 ("panja.msg.length",        "Msg Length",    base.DEC)
local pf_msg_domain   = ProtoField.uint8 ("panja.msg.domain",        "Domain",        base.HEX)

-- PhastSimplePacket (shared inbound/outbound): Flags(1) Length(1) PacketNumber(1) Priority(1) FC(1)
local pf_msg_flags    = ProtoField.uint8 ("panja.msg.phast_flags",   "PHAST Flags",   base.HEX)
local pf_msg_plen     = ProtoField.uint8 ("panja.msg.phast_len",     "PHAST Length",  base.DEC)
local pf_msg_pktnum   = ProtoField.uint8 ("panja.msg.pkt_num",       "Packet Num",    base.DEC)
local pf_msg_ppri     = ProtoField.uint8 ("panja.msg.pkt_pri",       "PHAST Priority",base.DEC)
local pf_msg_fc       = ProtoField.uint8 ("panja.msg.fc",            "Function Code", base.HEX, MGMT_FC)
local pf_msg_data     = ProtoField.bytes ("panja.msg.data",          "Data")

-- DEVICE_OFFLINE body: subnet(1) + node(1) + unknown(1) + device_type(1)
local pf_off_subnet   = ProtoField.uint8 ("panja.offline.subnet",    "Subnet",        base.DEC)
local pf_off_node     = ProtoField.uint8 ("panja.offline.node",      "Node",          base.DEC)
local pf_off_type     = ProtoField.uint8 ("panja.offline.type",      "Device Type",   base.DEC, WIRE_DEV)

-- MCU_PRESENT / MCU_ACK body: McuAddress(6) + Port(2)
local pf_mcu_addr     = ProtoField.bytes ("panja.mcu.address",       "MCU Address")
local pf_mcu_port     = ProtoField.uint16("panja.mcu.port",          "MCU Port",      base.HEX)

-- MCU_LINK_STATE body: PacketLinkState(18 bytes)
local pf_ls_msglen    = ProtoField.uint8 ("panja.ls.msg_length",     "Msg Length",    base.DEC)
local pf_ls_client    = ProtoField.bytes ("panja.ls.client_addr",    "Client Address")
local pf_ls_mcu       = ProtoField.bytes ("panja.ls.mcu_addr",       "MCU Address")

panja.fields = {
    pf_hdr_length, pf_hdr_origin, pf_hdr_seq, pf_hdr_ack_seq, pf_hdr_pkt_type,
    pf_recv_msglen, pf_recv_domain, pf_recv_subnet, pf_recv_node,
    pf_lp_type, pf_lp_service, pf_lp_subnet,
    pf_msg_priority, pf_msg_length, pf_msg_domain,
    pf_msg_flags, pf_msg_plen, pf_msg_pktnum, pf_msg_ppri,
    pf_msg_fc, pf_msg_data,
    pf_off_subnet, pf_off_node, pf_off_type,
    pf_mcu_addr, pf_mcu_port,
    pf_ls_msglen, pf_ls_client, pf_ls_mcu,
}

-- ---------------------------------------------------------------------------
-- Helper: decode bit 0 (management flag) without bitwise operators.
-- Works on Lua 5.1, 5.2, 5.3, and LuaJIT.
-- ---------------------------------------------------------------------------
local function is_mgmt(flags)
    return (flags % 2) == 1  -- kPhastPacketFlagManagement = 0x01
end

-- kPhastDomain = 0x1e — present at body[1] in inbound PacketReceivedMessage (MCU→client)
-- and at body[2] in outbound PacketSendMessage (client→MCU).
-- Used to distinguish these known kLink formats from diagnostic/unknown variants.
local PHAST_DOMAIN = 0x1e

-- ---------------------------------------------------------------------------
-- Dissector function
-- ---------------------------------------------------------------------------
function panja.dissector(buffer, pinfo, tree)
    local buf_len = buffer:len()
    if buf_len < 14 then return 0 end

    pinfo.cols.protocol:set("PANJA")

    local root = tree:add(panja, buffer(), "Panja PHAST Protocol")

    -- -----------------------------------------------------------------------
    -- PacketHeader (14 bytes — all packet types)
    -- Struct layout (packet.h):
    --   [0:2]  Length         (big-endian, total inclusive)
    --   [2:6]  OriginAddress  (6-byte IPX/MAC)
    --   [8:2]  SequenceNumber
    --   [10:2] AckSequenceNumber
    --   [12:1] unknown        (always 0)
    --   [13:1] PacketType
    -- -----------------------------------------------------------------------
    local hdr = root:add(buffer(0, 14), "Packet Header [14 bytes]")
    hdr:add(pf_hdr_length,   buffer(0,  2))
    hdr:add(pf_hdr_origin,   buffer(2,  6))
    hdr:add(pf_hdr_seq,      buffer(8,  2))
    hdr:add(pf_hdr_ack_seq,  buffer(10, 2))
    -- buffer(12, 1) — reserved, always 0, not shown
    local pkt_type = buffer(13, 1):uint()
    hdr:add(pf_hdr_pkt_type, buffer(13, 1))

    local type_name = PKT_TYPE[pkt_type] or string.format("UNKNOWN_0x%02x", pkt_type)
    local info      = type_name

    if buf_len <= 14 then
        pinfo.cols.info:set(info)
        return buf_len
    end

    local body_len = buf_len - 14

    -- -----------------------------------------------------------------------
    -- CLIENT_PRESENT (0x01) — broadcast with no body
    -- -----------------------------------------------------------------------
    if pkt_type == 0x01 then
        info = "CLIENT_PRESENT"

    -- -----------------------------------------------------------------------
    -- LINK (0x02) — device events or management packets.
    --
    -- Two known body formats, identified by the Domain byte (kPhastDomain=0x1e):
    --
    -- Inbound (MCU→client): PacketReceivedMessage at body[0..3], Domain at body[1]
    --   [0:4]  PacketReceivedMessage: MsgLen(1) Domain(1) Subnet(1) Node(1)
    --   [4:5]  PhastSimplePacket: Flags(1) Len(1) PktNum(1) Pri(1) FC(1)
    --   [9:5]  kBodyLinkExtra: unknown 5-byte region (always present in MCU frames)
    --   [14:]  Function payload (FunctionVersion, key mask, level byte, etc.)
    --
    -- Outbound (client→MCU): PacketSendMessage at body[0..2], Domain at body[2]
    --   [0:3]  PacketSendMessage: Priority(1) MsgLen(1) Domain(1)
    --   [3:3]  PhastLinkPacket: Type(1) Service(1) Subnet(1)
    --   [6:5]  PhastSimplePacket: Flags(1) Len(1) PktNum(1) Pri(1) FC(1)
    --   [11:]  Function payload
    -- -----------------------------------------------------------------------
    elseif pkt_type == 0x02 then
        local is_inbound  = body_len >= 2 and buffer(15, 1):uint() == PHAST_DOMAIN
        local is_outbound = (not is_inbound) and
                            body_len >= 3 and buffer(16, 1):uint() == PHAST_DOMAIN

        if is_inbound then
            -- Inbound: PacketReceivedMessage(4) + PhastSimplePacket(5) + extra(5) + payload
            if body_len < 9 then
                pinfo.cols.info:set(info .. " [truncated]")
                return buf_len
            end

            local sm = root:add(buffer(14, body_len), "Link Body (inbound MCU\226\134\146client)")

            local device_subnet = buffer(16, 1):uint()
            local device_node   = buffer(17, 1):uint()

            sm:add(buffer(14, 4), "PacketReceivedMessage [4 bytes]")
                :add(pf_recv_msglen, buffer(14, 1))
                :add(pf_recv_domain, buffer(15, 1))
                :add(pf_recv_subnet, buffer(16, 1))
                :add(pf_recv_node,   buffer(17, 1))

            local flags = buffer(18, 1):uint()
            local fc    = buffer(22, 1):uint()

            sm:add(buffer(18, 5), "PhastSimplePacket [5 bytes]")
                :add(pf_msg_flags,  buffer(18, 1))
                :add(pf_msg_plen,   buffer(19, 1))
                :add(pf_msg_pktnum, buffer(20, 1))
                :add(pf_msg_ppri,   buffer(21, 1))
                :add(pf_msg_fc,     buffer(22, 1))

            if buf_len > 23 then
                sm:add(buffer(23, math.min(5, buf_len - 23)), "Extra [5 bytes, unknown]")
            end
            if buf_len > 28 then
                sm:add(pf_msg_data, buffer(28))
            end

            if is_mgmt(flags) then
                local fc_name = MGMT_FC[fc] or string.format("MGMT_FC=0x%02x", fc)
                info = string.format("LINK %s s=%d n=%d", fc_name, device_subnet, device_node)

                -- VERSION: FunctionVersion at offset 28 (after 4+5+5 header + extra)
                -- Layout: DeviceType(1) Subnet(1) Node(1) FW.major(1) FW.minor(1) ...
                -- Note: device addr comes from PacketReceivedMessage (offset 16/17),
                --       not FunctionVersion.Subnet/Node (which are type constants).
                if fc == 0x01 and buf_len >= 33 then
                    local fv_dev  = buffer(28, 1):uint()
                    local fv_fmaj = buffer(31, 1):uint()
                    local fv_fmin = buffer(32, 1):uint()
                    local dev_name = WIRE_DEV[fv_dev] or string.format("type%d", fv_dev)
                    info = string.format("LINK VERSION %s s=%d n=%d fw=%d.%d",
                                         dev_name, device_subnet, device_node,
                                         fv_fmaj, fv_fmin)
                end
            else
                -- Device event; payload (key mask, level, etc.) also starts at offset 28
                local fc_name = LINK_FC[fc] or string.format("FC=0x%02x", fc)
                info = string.format("LINK s=%d n=%d %s", device_subnet, device_node, fc_name)

                if fc == 0x0a and buf_len >= 29 then
                    local keymask = buffer(28, 1):uint()
                    info = string.format("LINK s=%d n=%d KEY_STATE mask=0x%02x",
                                         device_subnet, device_node, keymask)
                elseif fc == 0x0b and buf_len >= 29 then
                    local level = buffer(28, 1):uint()
                    info = string.format("LINK s=%d n=%d LEVEL %d%%",
                                         device_subnet, device_node, level)
                end
            end

        elseif is_outbound then
            -- Outbound: PacketSendMessage(3) + PhastLinkPacket(3) + PhastSimplePacket(5) + payload
            if body_len < 11 then
                pinfo.cols.info:set(info .. " [truncated]")
                return buf_len
            end

            local sm = root:add(buffer(14, body_len), "Link Body (outbound client\226\134\146MCU)")

            sm:add(buffer(14, 3), "PacketSendMessage [3 bytes]")
                :add(pf_msg_priority, buffer(14, 1))
                :add(pf_msg_length,   buffer(15, 1))
                :add(pf_msg_domain,   buffer(16, 1))

            sm:add(buffer(17, 3), "PhastLinkPacket [3 bytes]")
                :add(pf_lp_type,    buffer(17, 1))
                :add(pf_lp_service, buffer(18, 1))
                :add(pf_lp_subnet,  buffer(19, 1))

            local flags = buffer(20, 1):uint()
            local fc    = buffer(24, 1):uint()

            sm:add(buffer(20, 5), "PhastSimplePacket [5 bytes]")
                :add(pf_msg_flags,  buffer(20, 1))
                :add(pf_msg_plen,   buffer(21, 1))
                :add(pf_msg_pktnum, buffer(22, 1))
                :add(pf_msg_ppri,   buffer(23, 1))
                :add(pf_msg_fc,     buffer(24, 1))

            if buf_len > 25 then
                sm:add(pf_msg_data, buffer(25))
            end

            if is_mgmt(flags) then
                local fc_name = MGMT_FC[fc] or string.format("MGMT_FC=0x%02x", fc)
                info = "LINK OUT " .. fc_name
            else
                local fc_name = LINK_FC[fc] or string.format("FC=0x%02x", fc)
                info = string.format("LINK OUT %s", fc_name)
            end

        else
            -- Unknown/diagnostic kLink format — show raw body
            root:add(pf_msg_data, buffer(14))
            info = "LINK [unknown format]"
        end

    -- -----------------------------------------------------------------------
    -- MCU_PRESENT (0x03) / MCU_ACK (0x05)
    --
    -- Body layout (PacketMcuPresent / PacketMcuAck, packet.h):
    --   [0:6]  McuAddress
    --   [6:2]  Port (big-endian)
    -- -----------------------------------------------------------------------
    elseif pkt_type == 0x03 or pkt_type == 0x05 then
        if body_len >= 8 then
            local label = pkt_type == 0x03 and "MCU Present Body" or "MCU Ack Body"
            local mp = root:add(buffer(14, 8), label .. " [8 bytes]")
            mp:add(pf_mcu_addr, buffer(14, 6))
            local port = buffer(20, 2):uint()
            mp:add(pf_mcu_port, buffer(20, 2))
            info = string.format("%s port=0x%04x", type_name, port)
        end

    -- -----------------------------------------------------------------------
    -- DEVICE_OFFLINE (0x08)
    --
    -- Body layout (PacketDeviceOffline, packet.h):
    --   [0:1]  Subnet
    --   [1:1]  Node
    --   [2:1]  unknown (always 0)
    --   [3:1]  Type (wire device type)
    -- -----------------------------------------------------------------------
    elseif pkt_type == 0x08 then
        if body_len >= 4 then
            local off   = root:add(buffer(14, 4), "Device Offline Body [4 bytes]")
            local sub   = buffer(14, 1):uint()
            local node  = buffer(15, 1):uint()
            local dtype = buffer(17, 1):uint()
            off:add(pf_off_subnet, buffer(14, 1))
            off:add(pf_off_node,   buffer(15, 1))
            off:add(pf_off_type,   buffer(17, 1))
            local dev_name = WIRE_DEV[dtype] or string.format("type%d", dtype)
            info = string.format("DEVICE_OFFLINE %s s=%d n=%d", dev_name, sub, node)
        end

    -- -----------------------------------------------------------------------
    -- MCU_LINK_STATE (0x10) — MCU reports link status to client
    --
    -- Body layout (PacketLinkState, packet.h — 18 bytes):
    --   [0:1]  MessageLength
    --   [1:3]  unknown (3 bytes)
    --   [4:6]  ClientAddress
    --   [10:6] McuAddress
    --   [16:2] unknown (2 bytes)
    -- -----------------------------------------------------------------------
    elseif pkt_type == 0x10 then
        if body_len >= 18 then
            local ls = root:add(buffer(14, 18), "MCU Link State Body [18 bytes]")
            ls:add(pf_ls_msglen, buffer(14, 1))
            ls:add(pf_ls_client, buffer(18, 6))
            ls:add(pf_ls_mcu,    buffer(24, 6))
        end
        info = "MCU_LINK_STATE"

    -- -----------------------------------------------------------------------
    -- LINK_RESET (0x0f) — link-layer reset; body format not yet documented
    -- -----------------------------------------------------------------------
    elseif pkt_type == 0x0f then
        info = "LINK_RESET"

    end

    pinfo.cols.info:set(info)
    return buf_len
end

-- ---------------------------------------------------------------------------
-- Register on IPX socket dissector table
-- ---------------------------------------------------------------------------
local ipx_table = DissectorTable.get("ipx.socket")
if ipx_table then
    -- MCU destination socket (client → MCU; also MCU discovery)
    ipx_table:add(0x1111, panja)

    -- example Landmark client socket (MCU → client events)
    -- Observed in Live-0419.pcapng: source socket = 0x4C90.
    ipx_table:add(0x4C90, panja)

    -- panja-bridge client port range
    for p = 0x4070, 0x407F do
        ipx_table:add(p, panja)
    end
else
    report_failure("panja.lua: ipx.socket dissector table not found — " ..
                   "is IPX support compiled into this Wireshark build?")
end
