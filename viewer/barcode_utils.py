import zebra
import random
import string
import barcode
from barcode.writer import ImageWriter
import qrcode

def generate_alphanum_codes(num, length, inst_name, existing_barcodes):
    characters = string.ascii_uppercase + string.digits
    barcodes = []
    # for i in range(num):
    while len(barcodes) < num:
        new_barcode_end = ''.join(random.choice(characters) for _ in range(length))
        new_barcode = inst_name + new_barcode_end
        if new_barcode not in existing_barcodes:
            barcodes.append(new_barcode)
            existing_barcodes.append(new_barcode)
    return barcodes

def generate_barcode(code):
    qr = qrcode.QRCode(
    version=1,  # controls the size of the QR Code
    error_correction=qrcode.constants.ERROR_CORRECT_L,  # controls the error correction used for the QR Code
    box_size=10,  # controls how many pixels each “box” of the QR code is
    border=1,  # controls how many boxes thick the border should be
    )
    qr.add_data(code)
    qr.make(fit=True)
    # Create an image from the QR Code instance
    img = qr.make_image(fill='black', back_color='white')
    # Save the image to a file
    filename = "barcodes/" + code + ".png"
    img.save(filename)
