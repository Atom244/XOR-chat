import random

# XOR-шифрование, работаем с байтами, чтобы корректно шли любые символы
def xor_encrypt(text, key):
    text_bytes = text.encode("utf-8")
    key_bytes = key.encode("utf-8")

    encrypted = []
    for i, b in enumerate(text_bytes):
        encrypted.append(b ^ key_bytes[i % len(key_bytes)])

    return bytes(encrypted).hex()


def xor_decrypt(hex_cipher, key):
    try:
        cipher_bytes = bytes.fromhex(hex_cipher)
        key_bytes = key.encode("utf-8")

        decrypted = []
        for i, b in enumerate(cipher_bytes):
            decrypted.append(b ^ key_bytes[i % len(key_bytes)])

        return bytes(decrypted).decode("utf-8")
    except Exception:
        return "[decode error]"


# Простейшая RSA-схема для передачи ключа (учебный вариант)
P = 61
Q = 53
N = P * Q
E = 17
D = 2753


def rsa_decrypt_key(cipher_array):
    result = []
    for num in cipher_array:
        char_code = pow(num, D, N)
        result.append(chr(char_code))
    return "".join(result)
