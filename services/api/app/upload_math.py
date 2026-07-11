def expected_chunk_size(total_size: int, chunk_size: int, chunk_index: int) -> int:
    offset = chunk_index * chunk_size
    remaining = total_size - offset
    return min(chunk_size, remaining)
