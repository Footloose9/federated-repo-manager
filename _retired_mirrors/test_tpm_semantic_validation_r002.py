import struct
import unittest

NV_PROPERTY = 0x01000000
CAP_HANDLES = 0x00000001


def u16(n):
    return struct.pack(">H", n)


def u32(n):
    return struct.pack(">I", n)


def make_response(capability, property_value, handles, rc=0, more=False):
    body = bytes([1 if more else 0]) + u32(capability) + u32(property_value) + u32(len(handles))
    body += b"".join(u32(h) for h in handles)
    return u16(0x8001) + u32(10 + len(body)) + u32(rc) + body


def validate_response(response, requested_property=NV_PROPERTY):
    if len(response) < 23:
        raise ValueError("response too short")
    tag, size, rc = struct.unpack(">HII", response[:10])
    if tag != 0x8001 or size != len(response) or rc != 0:
        raise ValueError("invalid TPM response header or nonzero response code")
    capability, property_value, count = struct.unpack(">III", response[11:23])
    if capability != CAP_HANDLES or property_value != requested_property:
        raise ValueError("capability or property mismatch")
    expected = 23 + count * 4
    if expected != len(response):
        raise ValueError("handle count/response length mismatch")
    handles = [struct.unpack(">I", response[i:i + 4])[0] for i in range(23, expected, 4)]
    for handle in handles:
        if (handle & 0xFF000000) != NV_PROPERTY:
            raise ValueError("returned handle is not in NV index range")
        if handle < requested_property:
            raise ValueError("returned handle precedes requested property")
    return handles


class SemanticValidationTests(unittest.TestCase):
    def test_valid_nv_handle(self):
        self.assertEqual(validate_response(make_response(CAP_HANDLES, NV_PROPERTY, [0x01000001])), [0x01000001])

    def test_rejects_anomalous_pcr_property_and_handle(self):
        with self.assertRaises(ValueError):
            validate_response(make_response(CAP_HANDLES, 0x0000000C, [0x00000002]))

    def test_rejects_pcr_handle_even_with_correct_property(self):
        with self.assertRaises(ValueError):
            validate_response(make_response(CAP_HANDLES, NV_PROPERTY, [0x00000002]))

    def test_rejects_nonzero_response_code(self):
        with self.assertRaises(ValueError):
            validate_response(make_response(CAP_HANDLES, NV_PROPERTY, [], rc=0x00000184))

    def test_rejects_count_length_mismatch(self):
        response = make_response(CAP_HANDLES, NV_PROPERTY, [0x01000001])[:-4]
        with self.assertRaises(ValueError):
            validate_response(response)


if __name__ == "__main__":
    unittest.main()
