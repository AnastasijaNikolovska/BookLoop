import re


def isbn13_check_digit(first12):
    total = sum(
        int(digit) * (1 if index % 2 == 0 else 3)
        for index, digit in enumerate(first12)
    )
    return (10 - total % 10) % 10


def is_valid_isbn13(isbn):
    if not isbn or not re.fullmatch(r'[0-9]{13}', isbn):
        return False
    return isbn13_check_digit(isbn[:12]) == int(isbn[12])


def normalize_isbn(isbn):
    """
    Removes hyphens/spaces and converts a valid ISBN-10 to ISBN-13.
    Anything that is not a valid ISBN is returned cleaned but unchanged,
    so that validation can reject it. Empty input returns None.
    """
    if not isbn:
        return None
    clean = re.sub(r'[\s-]', '', isbn).upper()
    if re.fullmatch(r'[0-9]{9}[0-9X]', clean):
        total = sum(
            (10 if char == 'X' else int(char)) * (10 - index)
            for index, char in enumerate(clean)
        )
        if total % 11 == 0:
            core = '978' + clean[:9]
            return core + str(isbn13_check_digit(core))
    return clean or None