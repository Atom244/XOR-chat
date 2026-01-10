import random
import string

# ===================== XOR-ШИФРОВАНИЕ =====================

def generate_key(length=16):
    return ''.join(random.choice(string.ascii_letters + string.digits) for _ in range(length))

def xor_encrypt(text, key):
    return ''.join([chr(ord(c) ^ ord(key[i % len(key)])) for i, c in enumerate(text)])

def xor_decrypt(cipher, key):
    return ''.join([chr(ord(c) ^ ord(key[i % len(key)])) for i, c in enumerate(cipher)])
