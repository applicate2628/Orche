#include "segments.hpp"

#include <iostream>

int main() {
    std::size_t count;
    if (!(std::cin >> count) || count > 12) return 2;
    std::vector<Segment> segments(count);
    for (auto& s : segments) {
        if (!(std::cin >> s.a.x >> s.a.y >> s.b.x >> s.b.y)) return 2;
    }
    const auto result = split_segments(segments);
    std::cout << result.size() << '\n';
    for (const auto& s : result) {
        std::cout << s.a.x << ' ' << s.a.y << ' ' << s.b.x << ' ' << s.b.y << '\n';
    }
}
