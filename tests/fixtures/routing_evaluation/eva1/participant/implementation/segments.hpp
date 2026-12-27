#pragma once

#include <vector>

struct Point { int x, y; };
struct Segment { Point a, b; };

std::vector<Segment> split_segments(const std::vector<Segment>& segments);
