"""Exact bounded C-json length calculation; original typed codec is unchanged.

Never canonicalizes a full large row or BLOB. The SQL caller must retain the
original SQLITE_LIMIT_LENGTH=8MiB before fetching and encoded-row cap16MiB.
"""

MAX_ROW=8*1024**2
MAX_ENCODED=16*1024**2
CHUNK_CODEPOINTS=16384
MAX_JSON_PIECE=12*CHUNK_CODEPOINTS+2

def need(ok,why):
    if not ok:raise ValueError(why)

class FastLength:
    def __init__(self,original):
        self.original=original
        self.text_empty=len(original.canonical(original.scalar('')))
        self.blob_empty=len(original.canonical(original.scalar(b'')))

    def string_length(self,value,limit=MAX_ENCODED):
        need(type(value)is str,'SQLITE_TEXT_TYPE_UNSUPPORTED')
        total=2
        need(total<=limit,'TYPED_ENCODED_ROW_BOUND')
        for start in range(0,len(value),CHUNK_CODEPOINTS):
            piece=value[start:start+CHUNK_CODEPOINTS]
            # Checked before encoding: a piece can escape to at most12 bytes per
            # codepoint; no row-sized escaped str/bytes allocation is attempted.
            need(12*len(piece)+2<=MAX_JSON_PIECE,'CJSON_PIECE_ALLOCATION_BOUND')
            if not piece.isascii():
                try:piece.encode('utf-8','strict')
                except UnicodeEncodeError:raise ValueError('SQLITE_TEXT_UNICODE_UNSUPPORTED') from None
            encoded=self.original.canonical(piece)
            need(len(encoded)<=MAX_JSON_PIECE,'CJSON_PIECE_ALLOCATION_BOUND')
            total+=len(encoded)-2
            need(total<=limit,'TYPED_ENCODED_ROW_BOUND')
        return total

    def scalar_length(self,value,limit=MAX_ENCODED):
        if type(value)is str:
            fixed=self.text_empty-2
            need(fixed<=limit,'TYPED_ENCODED_ROW_BOUND')
            return fixed+self.string_length(value,limit-fixed)
        if type(value)is bytes:
            # The original BLOB spelling is lower-case hex without escapes.
            # Derive its wrapper from original scalar/canonical, never v.hex()
            # for a large value. Existing codec's BLOB length already is O(1).
            result=self.blob_empty+2*len(value)
        elif value is None or type(value)in(int,float):
            result=len(self.original.canonical(self.original.scalar(value)))
        else:raise ValueError('SQLITE_VALUE_TYPE_UNSUPPORTED')
        need(result<=limit,'TYPED_ENCODED_ROW_BOUND');return result

    def columns_fixed_bytes(self,columns):
        need(len(columns)<=2048,'TYPED_COLUMN_BOUND')
        result=2+max(0,len(columns)-1)
        for name in columns:
            result+=self.string_length(name)+1
            need(result<=MAX_ENCODED,'TYPED_ENCODED_ROW_BOUND')
        return result

    def row_length(self,fixed,row):
        result=fixed
        for value in row:
            result+=self.scalar_length(value,MAX_ENCODED-result)
            need(result<=MAX_ENCODED,'TYPED_ENCODED_ROW_BOUND')
        return result
