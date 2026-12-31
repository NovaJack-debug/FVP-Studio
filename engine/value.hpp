#pragma once
#include "program.hpp"
#include <array>
#include <cmath>
#include <cstddef>
#include <cstring>
#include <limits>
#include <vector>

namespace fvp {
enum class Tag : Byte { Nil, True, Int, Float, Literal, String, Table };

// 32-bit payload as in the original. Bytes 1..3 are not part of a normal value.
struct Value {
    Tag tag = Tag::Nil;
    std::uint32_t bits = 0;

    static Value boolean(bool yes) { return {yes ? Tag::True : Tag::Nil, 0}; }
    static Value integer(std::int32_t n) { return {Tag::Int, std::uint32_t(n)}; }
    static Value floating(float n) {
        std::uint32_t raw;
        static_assert(sizeof(float) == sizeof(raw) && std::numeric_limits<float>::is_iec559);
        std::memcpy(&raw, &n, sizeof(raw));
        return {Tag::Float, raw};
    }
    bool is(Tag type) const { return tag == type; }
    bool numeric() const { return is(Tag::Int) || is(Tag::Float); }
    bool text() const { return is(Tag::Literal) || is(Tag::String); }
    bool managed() const { return is(Tag::String) || is(Tag::Table); }
    std::int32_t integer() const {
        std::int32_t n;
        std::memcpy(&n, &bits, sizeof(n));
        return n;
    }
    float floating() const {
        float n;
        std::memcpy(&n, &bits, sizeof(n));
        return n;
    }
    double number() const { return is(Tag::Int) ? double(integer()) : double(floating()); }
};
static_assert(sizeof(Value) == 8 && offsetof(Value, bits) == 4);

inline bool within(Value v, int low, int high) {
    return v.is(Tag::Int) && v.integer() >= low && v.integer() <= high;
}

template<class T, std::size_t Capacity>
struct Pool {
    std::array<T, Capacity> objects{};
    std::array<unsigned, Capacity> refs{};
    std::array<unsigned, Capacity> available{};
    // Signed 16-bit deltas are stored as raw words. Cross-thread copies
    // and releases are attributed to the thread executing the opcode.
    std::array<std::array<std::uint16_t, Capacity>,32> ledger{};
    unsigned used = 0;

    Pool() {
        for (unsigned i = 0; i < Capacity; ++i) available[i] = i;
    }
    unsigned allocate(unsigned owner) {
        check(used < Capacity, "reference pool exhausted");
        const unsigned i = available[used++];
        refs[i] = 1;
        ledger[owner][i] = 1;
        return i;
    }
    void retain(unsigned i, unsigned owner) {
        check(refs.at(i) > 0 && refs[i] < 32767, "invalid reference count");
        ++refs[i];
        ++ledger[owner][i];
    }
    bool drop(unsigned i, int count = 1) {
        check(refs.at(i) && count <= int(refs[i]) && int(refs[i])-count <= 32767,
              "invalid release count");
        refs[i] = unsigned(int(refs[i])-count);
        if (refs[i]) return false;
        available[--used] = i;
        return true;
    }
};

struct Table {
    struct Cell { int key; Value value; };
    std::vector<Cell> cells;
    unsigned probe = 0;

    // On a miss, the original inserts at the last probed midpoint. That
    // differs from lower_bound. E.g. keys 4,-15,22 become [-15,22,4].
    std::pair<unsigned, bool> find(int key) {
        probe = 0;
        int left = 0, right = int(cells.size()) - 1, middle = 0;
        while (left <= right) {
            middle = left + (right - left) / 2;
            probe = unsigned(middle);
            const auto current = cells[unsigned(middle)].key;
            if (current == key) return {unsigned(middle), true};
            if (current < key) left = middle + 1;
            else right = middle - 1;
        }
        return {unsigned(middle), false};
    }
    Value& getOrInsert(int key) {
        const auto [at, found] = find(key);
        if (!found) {
            check(cells.size() < 65536, "model table size limit");
            cells.insert(cells.begin() + at, Cell{key, {}});
        }
        return cells[at].value;
    }
};

// Values move into slots. Only an explicit copy shares a reference. Thread
// exit applies the ledger in pool order without visiting the operand stack.
class Values {
    friend struct SnapshotCodec;
    const Program& code;
    Pool<std::string, 128> strings;
    Pool<Table, 256> tables;
    unsigned owner = 0;

    void dropObject(Value v, int count) {
        if (v.is(Tag::String) && strings.drop(v.bits, count)) strings.objects[v.bits].clear();
        if (v.is(Tag::Table) && tables.drop(v.bits, count)) {
            auto& cells = tables.objects[v.bits].cells;
            // Engine::AdjustTableRef recurses directly into the pools.
            for (const auto& cell : cells) dropObject(cell.value, 1);
            cells.clear();
        }
    }

public:
    explicit Values(const Program& program) : code(program) {}
    void useThread(unsigned id) { check(id < 32, "thread index"); owner = id; }
    void stopThread(unsigned id) {
        const auto drain = [&](auto& entries, Tag type) {
            for (unsigned i = 0; i < entries.size(); ++i)
                if (entries[i]) dropObject({type, i}, signed16(std::exchange(entries[i], 0)));
        };
        drain(strings.ledger.at(id), Tag::String);
        drain(tables.ledger.at(id), Tag::Table);
    }

    void restore(const Values& saved) {
        check(&code == &saved.code, "different script in VM snapshot");
        strings = saved.strings;
        tables = saved.tables;
    }

    std::size_t storage() const {
        std::size_t bytes = 0;
        for (const auto& s : strings.objects) bytes += s.size();
        for (const auto& t : tables.objects) bytes += t.cells.size() * sizeof(Table::Cell);
        return bytes;
    }

    Value makeString(std::string text) {
        const unsigned id = strings.allocate(owner);
        strings.objects[id] = std::move(text);
        return {Tag::String, id};
    }

    Value eventTable(int kind, int x, int y) {
        const unsigned id = tables.allocate(owner);
        // InputGetEvent reads the word at result+2, unlike the usual payload
        // at result+4. In a zero-backed thread it fills slot 0 even when
        // the newly allocated result points at another slot.
        auto& cells = tables.objects[0].cells;
        for (const auto& c : cells)
            check(!c.value.managed(), "InputGetEvent overwrite of managed cells is unsupported");
        cells = {{0, Value::integer(kind)}, {1, Value::integer(x)}, {2, Value::integer(y)}};
        return {Tag::Table, id};
    }

    Value copy(Value v) {
        if (v.is(Tag::String)) strings.retain(v.bits, owner);
        if (v.is(Tag::Table)) tables.retain(v.bits, owner);
        return v;
    }
    void release(Value v) {
        if (v.is(Tag::String)) --strings.ledger[owner].at(v.bits);
        if (v.is(Tag::Table)) --tables.ledger[owner].at(v.bits);
        dropObject(v, 1);
    }
    void put(Value& dest, Value incoming) {
        release(dest);
        dest = incoming;
    }
    std::string_view text(Value v) const {
        if (v.is(Tag::String)) return strings.objects.at(v.bits);
        check(v.is(Tag::Literal) && v.bits >= 1, "expected string");
        auto p = v.bits - 1;
        const auto bytes = code.readString(p, code.end);
        return bytes.substr(0, bytes.find('\0'));
    }
    Value getElement(Value table, Value key) {
        Value result{Tag::Nil, key.bits}; // a miss clears only the original key tag
        if (table.is(Tag::Table) && key.is(Tag::Int)) {
            auto& object = tables.objects.at(table.bits);
            const auto [at, found] = object.find(key.integer());
            if (found) result = copy(object.cells[at].value);
        }
        release(key);
        return result;
    }
    void setElement(Value& table, Value key, Value value) {
        check(key.is(Tag::Int), "only integer table keys are modelled");
        if (!table.is(Tag::Table)) put(table, {Tag::Table, tables.allocate(owner)});
        put(tables.objects.at(table.bits).getOrInsert(key.integer()), value);
    }
    Value negate(Value v) {
        if (v.is(Tag::Int)) return {Tag::Int, 0u - v.bits};
        if (v.is(Tag::Float)) return {Tag::Float, v.bits ^ 0x80000000u};
        release(v);
        return {};
    }

    // Inputs are consumed. Windows collation is approximated by byte ordering
    // for the limited string examples. Never decode or print script text.
    Value binary(Op op, Value lhs, Value rhs) {
        Value result;
        if (op == Op::Add && lhs.text() && rhs.text()) {
            const auto a = text(lhs), b = text(rhs);
            check(a.size() + b.size() <= (1u << 20), "model string size limit");
            result = makeString(std::string(a) + std::string(b));
        } else if (op >= Op::Add && op <= Op::Mod) {
            result = arithmetic(op, lhs, rhs);
        } else if (op == Op::Bittest) {
            if (lhs.is(Tag::Int) && rhs.is(Tag::Int))
                result = Value::boolean((lhs.bits & (1u << (rhs.bits & 31))) != 0);
        } else if (op == Op::And || op == Op::Or) {
            // Managed slots have already been cleared by Release in these two handlers.
            const bool a = !lhs.is(Tag::Nil) && !lhs.managed();
            const bool b = !rhs.is(Tag::Nil) && !rhs.managed();
            result = Value::boolean(op == Op::And ? a && b : a || b);
        } else {
            result = Value::boolean(compare(op, lhs, rhs));
        }
        release(lhs);
        release(rhs);
        return result;
    }

private:
    static Value arithmetic(Op op, Value a, Value b) {
        if (!a.numeric() || !b.numeric()) return {};
        if (a.is(Tag::Int) && b.is(Tag::Int)) {
            if (op == Op::Add) return {Tag::Int, a.bits + b.bits};
            if (op == Op::Sub) return {Tag::Int, a.bits - b.bits};
            if (op == Op::Mul) return {Tag::Int, a.bits * b.bits};
            const auto x = a.integer(), y = b.integer();
            check(y != 0 && !(x == std::numeric_limits<std::int32_t>::min() && y == -1),
                  "integer division outside model");
            return Value::integer(op == Op::Div ? x / y : x % y);
        }
        if (op == Op::Mod) return {};
        const double x = a.number(), y = b.number();
        if (op == Op::Add) return Value::floating(float(x + y));
        if (op == Op::Sub) return Value::floating(float(x - y));
        if (op == Op::Mul) return Value::floating(float(x * y));
        check(y != 0, "float division by zero outside model");
        return Value::floating(float(x / y));
    }

    bool compare(Op op, Value a, Value b) const {
        bool equal = false, less = false, greater = false;
        if (a.numeric() && b.numeric()) {
            equal = a.tag == b.tag && a.number() == b.number();
            less = a.number() < b.number();
            greater = a.number() > b.number();
        } else if (a.text() && b.text()) {
            const int cmp = text(a).compare(text(b));
            equal = cmp == 0;
            less = cmp < 0;
            greater = cmp > 0;
        } else if (a.is(Tag::True)) {
            // The original equality matrix has one asymmetric entry [1,5].
            equal = !b.is(Tag::Nil) && !b.is(Tag::String);
        } else if (b.is(Tag::True)) {
            equal = !a.is(Tag::Nil);
        } else {
            equal = a.is(Tag::Nil) && b.is(Tag::Nil);
        }
        switch (op) {
        case Op::Eq: return equal;
        case Op::Ne: return !equal;
        case Op::Gt: return greater;
        case Op::Ge: return !less;
        case Op::Lt: return less;
        case Op::Le: return !greater;
        default: throw std::runtime_error("expected comparison opcode");
        }
    }
};
} // namespace fvp
